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
| ≤ 0.03 USD per text session | `cost_usd.session_p95`, `session_max`, `sessions_over_cap` |
| Region preparation cap (set after the first 10 regions) | `cost_usd.region_mean`, `region_max` |

`cost_usd.unscoped_calls` counts calls outside any scope (example sentences, the whole-Video
preparation path; Quick review makes no model calls). A large number means some session cost is
missed.
