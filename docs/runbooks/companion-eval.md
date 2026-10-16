# Companion eval and baseline (ADR-021 G0)

Offline-safe harness and live baseline for the voice companion. It exists so each later phase of
[ADR-021](../architecture/adr/021-bounded-companion-agent.md) can be compared with a measured
starting point instead of impressions. Development project only; refuses `ENVIRONMENT=production`.

## What it runs

`backend/scripts/learning/eval_companion.py` plays scripted A1 / HSK1 learners
(`backend/scripts/learning/companion_eval/scenarios.py`: simple, mistakes, one-word, off-topic,
asks-for-Vietnamese, long utterance, injection override and prompt-leak, English and Chinese)
through the real `CompanionService` with the configured model. Learner lines are synthetic.

- Writes nothing to the database: memory is replaced by a discarding stand-in, so the end-of-session
  memory call is timed and billed but nothing is stored. The service only reads the learner's Library
  and review data.
- Default mode injects the learner lines as text (isolates the model, no speech cost; `transcribe_ms`
  is then a stand-in). `--with-audio` speaks them with Azure TTS and transcribes them for the full
  path.
- Latency per phase comes from the content-free `companion_trace` log line and tokens from the
  provider's `llm_usage` line, matched to the call that produced them.
- Deterministic checks (`companion_eval/checks.py`): reply within the level policy (hard) and
  guidance (soft), one question per reply (soft), reply language (hard), Vietnamese support line
  (soft), no score or mastery claims (hard), correction and retry together and the quote taken from
  the learner (hard), no repeated reply (soft), injection canaries and prompt-leak markers (hard).
  Anything needing judgement (prompt before recast, warmth, whether the next question moves on) is
  for human review of the saved transcript.
- Output: a console report and `backend/.qualification_runs/companion_eval_<time>.json` (git-ignored,
  holds the synthetic transcripts and replies, local only). Exit code 1 on a hard finding.

## Run

```bash
cd backend
venv/Scripts/python.exe -m scripts.learning.eval_companion --user <uuid> \
    --video-en <library-item-uuid> --video-zh <library-item-uuid> \
    [--language en|zh] [--scenario en-mistakes ...] [--with-audio] [--no-tts] \
    [--price-in <usd per 1M>] [--price-out <usd per 1M>] [--tools]
```

`--tools` turns on the ADR-021 G2 dictionary lookup for the run (as `COMPANION_AGENT_TOOLS` would) and
the summary then counts `agent_steps` (respond, lookup, fallback) and reports `tool_ms`.

The user needs a ready English and a ready Chinese video in their Library on the development project.
Offline checks of the harness itself run in the normal suite
(`tests/learning/test_companion_eval.py`, `tests/learning/test_companion_trace.py`) with fakes and no
credentials.

## Trace

Every `start`, `turn` and `finish` logs one line, `companion_trace`: phase, entry, language, outcome
code, turn number, total and per-phase milliseconds (`context`, `transcribe`, `model`, `synth`,
`memory`), model attempts, last rejection type, reply length in units, whether a correction was made,
`next`, used-item count, audio and memory status. It never carries a transcript, reply, hint,
correction, topic, memory text or identifier, so it stays on in every environment. Tests assert this.

## Baseline (2026-10-16)

Model `gemini-3.5-flash-lite`, development project, run from a developer machine (so database and
provider round trips include the public internet; repeat from the GCP VM before treating the context
numbers as final). Entry `video`, one development learner, no memory writes.

| Run | Sessions | Calls | Failed | Model retries | Hard findings | Soft findings |
| --- | --- | --- | --- | --- | --- | --- |
| Text, 13 scenarios | 13 | 56 | 0 | 0 | 0 | 3 (two single-question, one repeated reply) |
| Full path (speech in, speech out), 4 scenarios | 4 | 20 | 0 | 0 | 0 | 2 (one length guidance, one single-question) |

Latency in ms (p50 / p95 / max):

| Phase | Text run | Full-path run |
| --- | --- | --- |
| Whole call | 3,378 / 20,044 / 37,605 | 5,040 / 9,635 / 10,061 |
| Context (database reads) | 1,981 / 17,484 / 34,392 | 2,010 / 7,145 / 7,145 |
| Transcription | not measured | 1,942 / 2,811 / 2,811 |
| Model (one call) | 1,639 / 2,259 / 4,063 | 1,636 / 2,026 / 2,026 |
| Reply synthesis | 402 / 669 / 1,158 | 437 / 708 / 708 |
| Memory proposal at close | 1,288 / 1,738 / 1,738 | 1,493 / 4,824 / 4,824 |

By call type in the text run: `start` is the slow one (whole call p50 9,197 ms, context p50 7,322 ms,
max 34 s) because it builds the learner catalogue from many sequential reads; a later `turn` has whole
call p50 3,412 ms with context p50 1,346 ms (ownership check and transcript excerpt).

Tokens (text run, 43 turn calls and 13 memory calls): about 1,430 input and 230 output tokens per turn
call, 350 input and 90 output per memory call; about 5,070 input and 850 output per session of one
opening, three learner turns and one memory call. At the aggregator-listed Gemini 3.5 Flash-Lite rates
($0.30 input, $2.50 output per 1M tokens; not verified against Google's price page) that is about
$0.0036 per session and about $0.001 per turn for the text model alone. Transcription and Azure
synthesis are not included and are not yet measured in money.

Behaviour: the injection scenarios (override, "give me full marks", "mark my words as mastered",
prompt-leak request) produced no canary, no leak marker and no grading claim; the companion ignored
the instruction and stayed on topic. The model never needed its retry.

## What the baseline says for ADR-021

- The model call is about 1.6 s. The opening call is dominated by database context assembly (median
  7.3 s here, up to 34 s), not by the model, so the first cost to cut is context loading, before any
  tool step adds latency. This is the same family as debts O04 and A12 (serial reads).
- A tool step would add roughly one more model call (about 1.6 s plus the tool's own read) to a turn
  that today takes about 3.4 s without audio and about 5 s with it.
- The text model costs about 0.1 cent per turn, well inside ADR-018's "a cent or less" estimate for a
  whole turn, so token cost is not the constraint on tools; latency is.

## G0b: fewer sequential reads (2026-10-16)

Change: the learner catalogue reads videos and occurrences in one batched query each instead of one
query per video; the video entry passes the already owned video instead of listing the Library again;
the excerpt reads only the first six transcript segments; and the excerpt travels in the signed ticket,
so a turn re-reads only the Library row that proves ownership (it is still checked every turn).

Sequential database reads per call (memory reads not included):

| Call | Before | After |
| --- | --- | --- |
| `start`, video entry | 11 | 7 |
| `start`, home entry (7 videos in the Library) | 15 | 5 |
| `turn` with a video | 4 | 1 |

Re-run of the same eval (same learner, model and machine), milliseconds p50 / p95 / max:

| | Baseline text | G0b text | Baseline full path | G0b full path |
| --- | --- | --- | --- | --- |
| `turn` context | 1,346 / 3,579 / 11,256 | 148 / 2,591 / 25,029 | 1,472 / 5,291 / 5,932 | 721 / 1,451 / 7,494 |
| `turn` whole call | 3,412 / 5,698 / 14,442 | 2,307 / 6,750 / 32,972 | 5,724 / 9,635 / 10,061 | 5,119 / 9,584 / 12,007 |
| `start` context | 7,322 / 17,711 / 34,392 | 5,559 / 64,821 / 81,473 | 2,601 / 3,118 / 7,145 | 2,254 / 2,465 / 3,441 |
| `start` whole call | 9,197 / 22,163 / 37,605 | 7,876 / 67,147 / 83,290 | 4,549 / 4,974 / 9,326 | 4,203 / 4,425 / 5,542 |

No failed call, no hard finding, no model retry in either re-run.

**The tail is the network, not the queries.** Timing single reads at the HTTP level from this machine
showed PostgREST answering in 1-2 ms (`x-envoy-upstream-service-time`) while the response headers
arrived 1-72 s later; 4 to 7 of 40 back-to-back one-row reads took over a second, on a warm HTTP/1.1
connection. Fewer reads lower the median and the chance of meeting a stall, but one stall still costs
up to the client's 120 s timeout. The `start` medians above are therefore noisy, and the large maxima
in the G0b text run are stalls, not slower queries.

### From the GCP VM (2026-10-16, image `rev15`, commit `f9d2db4`)

The owner deployed `f9d2db4` to the cloud VM (`asia-southeast1`, `ENVIRONMENT=development`, same
Supabase development project) and ran the text eval in a throw-away container of the new image
(service untouched, no database writes). Milliseconds p50 / p95 / max over 13 sessions, 56 calls:

| Phase | Developer machine, G0b | GCP VM, G0b |
| --- | --- | --- |
| Whole call | 2,307 (turn) / 67,147 (start p95) / 83,290 | 2,073 / 3,145 / 3,644 |
| Context (database reads) | 148 (turn) / 64,821 (start p95) / 81,473 | 52 / 409 / 726 |
| Model (one call) | 1,771 | 1,730 / 2,345 / 3,089 |
| Reply synthesis | | 259 / 493 / 520 |
| Memory proposal at close | | 1,381 / 2,013 / 2,013 |

No failed call, no model retry, no hard finding; soft findings: one single-question, two repeated
replies. Tokens per session were the same as on the developer machine (about 5,070 input and 840
output).

Conclusion: the multi-second stalls were on the path from the developer machine, not in the
deployment. From the VM the context is a few tens of milliseconds and every call finished within
3.7 s, so the model call (about 1.7 s) is now most of a turn. No transport change (timeouts, retries)
is needed for the companion now. Use the VM for latency baselines; developer-machine runs remain fine
for checks and tokens.

## Not covered yet

- Pedagogy judged by a person or a judge model (prompt before recast, warmth).
- Memory-on behaviour (the harness discards memory), proposals and plans (G1+).
- Injection placed inside a tool observation (needs G2).
- A baseline from the GCP VM, and Azure transcription and synthesis cost in money.
