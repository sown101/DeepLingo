# M1 pilot measurement

How to measure the M1 pilot gates ([M1 spec](../product/M1_VIDEO_SESSION_SPEC.md) section 5, "Pilot"):
sessions per learner, sessions that went all the way, Chinese videos and cost. Written 2026-10-19
with the S7 preparation; no pilot has run yet. Running this does not change any data.

## What is recorded

- The practice log (`v3.learner_practice_events`, 90 days) gets three S7 kinds next to the S4/S6 ones:
  `region_opened` (a newly chosen part), `companion_turn` (a successful companion turn about the video,
  the turn number only) and `session_summarized` (the learner pressed Finish; the server's summary,
  including whether the session went all the way).
- Every `llm_usage` log line carries `scope=<kind>:<id>` and `at=<UTC time>`:
  `region_preparation:<region id>` (extraction, enrichment and questions of a new part),
  `companion:<Library item>` and `lookup:<Library item>` (session cost); `none` for anything else.
  Speech (transcription, TTS, pronunciation) is not in these lines and is not priced here.

Requires migration `20261019210000_pilot_events_m1s7` on the pilot database. Log lines written before
the S7 code have `scope=none` and no time, and are reported as unscoped.

## Definitions

- **Session:** practice events of one learner in one Library video with no pause longer than
  30 minutes; a summary ends it. The end-of-session summary uses the same rule.
- **Went all the way:** the session has a summary whose `completed` flag is true: the learner used a
  tool (Dictation, Shadowing or a region question) or had three companion turns, then pressed Finish.
  Choosing a part is required to press Finish. Whether the learner needed help is not recorded; note
  it from the pilot sessions you watch.
- **Session cost:** companion and word-lookup calls of that video, each charged to exactly one
  session: the session it falls in, else the nearest session of that video within 5 minutes. A
  session with companion turns but no logged companion call is reported as missing usage
  (`sessions_missing_usage`), never as a free session. **Region cost:** every call of one region
  preparation; shared content, so it is counted once per new region, not per session.
- **Chinese videos:** distinct videos (not Library items), so learners finishing the same video
  count it once.

## Run

On the machine that has the pilot environment's configuration (never `ENVIRONMENT=production`;
the script refuses it):

```bash
cd backend
venv/Scripts/python.exe -m scripts.learning.pilot_metrics --days 14 --usage-log app.log worker.log --price gemini-2.5-flash=0.30,2.50
```

- `--usage-log`: the API and worker log files (any format that keeps the message text).
- `--price model=input,output`: USD per 1M tokens for each model in the logs; `*=…` prices the rest.
  Take the prices from the provider's current price page; the script does not know them.
- Without `--usage-log`/`--price` the report has no cost section.

The report prints and is saved to `backend/.qualification_runs/pilot_metrics_<time>.json`
(git-ignored, local only). Learners appear as salted pseudonyms, random per run unless `--salt` is
given; keep the salt private if you need the same pseudonyms across runs.

## Reading it against the gates

| Gate (spec) | Field |
|---|---|
| ≥ 6 learners with ≥ 3 sessions in 2 weeks | `learners_with_min_sessions` (`--days 14`) |
| ≥ 70% of sessions went all the way | `completion_rate`, with `funnel` to see where sessions stop |
| ≥ 3 Chinese videos all the way | `zh_videos_completed` |
| ≤ 0.03 USD per text session | `cost_usd.session_p95`, `session_max`, `sessions_over_cap`, `session_target_met` |
| Region preparation cap (set after the first 10 regions) | `cost_usd.region_mean`, `region_max` |

`cost_usd.unscoped_calls` counts calls outside any scope (example sentences, the whole-Video
preparation path; Quick review makes no model calls). A large number means some session cost is
missed.

- **Incomplete data and exclusions:** If token counts or prices are missing for any calls in a session
  or region, or if a session had companion turns but no companion calls were logged, its full cost is
  undetermined (`null`), never treated as 0 or a complete sum. Corrupted, negative, NaN or empty token
  counts are not silently dropped; calls with identifiable scope/model are preserved as uncomputed and
  tracked under `missing_tokens` and `invalid_tokens`. Unpriced sessions and regions are excluded
  from `session_mean`, `session_p95`, `region_mean`, and cost target conclusions. `cost_usd.sessions_unpriced`
  and `cost_usd.regions_unpriced` report how many were excluded, with reasons broken down by `missing_usage`,
  `missing_tokens`, `invalid_tokens`, and `missing_price`. Lines with `llm_usage` that cannot be parsed
  at all are tracked in `cost_usd.malformed_llm_usage_lines`.
- **Target conclusion:** If any session is unpriced (`sessions_unpriced > 0`), any `llm_usage` line is
  malformed (`malformed_llm_usage_lines > 0`), or any companion/lookup call could not be assigned to a session
  due to missing or corrupted timestamp or scope (`unassigned_session_calls > 0` matching evaluated videos),
  the report cannot conclude that the cost target was met (`session_target_met` is `null`), because uncomputed
  sessions, omitted calls, or unassigned usage could exceed the cap.
- **Unassigned session calls:** Companion and lookup calls that lack a valid UTC timestamp (`at`) or scope ID
  cannot be assigned to a session by the 5-minute grace window algorithm. They are counted separately under
  `cost_usd.unassigned_session_calls` (with breakdowns `unassigned_session_calls_missing_time` and
  `unassigned_session_calls_missing_scope`).
- **Missing models and wildcard pricing:** A call with a missing or unidentifiable model (`model="unknown"`)
  cannot be priced, even when a wildcard price (`*`) is configured. Wildcard prices apply only to valid named
  models that do not have their own specific price entry.
- **Valid 0 USD costs:** Sessions without model calls (e.g. dictation/shadowing only) or calls with 0 tokens
  have a legitimate cost of 0.0 USD and are included in averages and target checks.
- **Unlogged call limitation:** Offline log analysis relies entirely on logged `llm_usage` lines. It cannot
  detect model calls that completely failed to log or never appeared in the log files.

## Daily cost report (offline)

`scripts/learning/llm_cost_report.py` prices `llm_usage` lines on their own, without the database:
it reads only the log files given and calls no model. It reuses the same parser and price rule as
`pilot_metrics` and groups calls by UTC day (from `at`), model, task (`response_model`) and scope kind.

```bash
cd backend
venv/Scripts/python.exe -m scripts.learning.llm_cost_report --usage-log app.log worker.log \
    --price gemini-2.5-flash=0.30,2.50 --json cost.json --csv cost.csv
```

- Prices: same `--price model=input,output` (USD per 1M tokens, `*` for the rest) as above.
  Both `pilot_metrics` and `llm_cost_report` enforce finite non-negative numbers and reject negative,
  NaN, infinite prices, or invalid tokens.
- A call is priced only if its model has a price and the line logged both `prompt_tokens` and
  `completion_tokens`. Empty, negative, or NaN tokens keep the call as uncomputed in `calls_missing_tokens`
  and `calls_invalid_tokens`, never as 0 USD. A missing model name cannot be priced even with a wildcard `*`.
  Unclassifiable lines containing `llm_usage` are counted in `malformed_llm_usage_lines` and prevent a
  `complete` status. Each row has `status`: `complete` (`cost_usd` set), `partial` (`cost_usd` empty,
  `cost_usd_computed` is the priced part only) or `not_computed`. `totals.models_without_price` lists
  models to add a price for (including `unknown` if any model was missing).
- Lines written before S7 have no time and are grouped under an empty `day`.
- Token sums cover only calls whose two counts were logged. Calls with missing counts are uncomputed,
  never treated as 0 USD. The tool cannot detect calls that never appeared in the log.
