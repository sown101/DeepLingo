# M2.3c integration check: real local PostgreSQL, fake AI host (2026-10-22)

Suite: `backend/tests/integration/test_budget_pipeline_pg.py` (12 tests). Skipped unless `DEEPLINGO_IT_PG_RUNTIME`
points at a disposable cluster; the Windows suite therefore reports 12 skipped, not failures.

Run: WSL, Python 3.12, from the Linux wheels of `requirements.lock` (the lock targets 3.13; this run is a version
difference to keep in mind), PostgreSQL 16.15 from `ledger_pg_runtime_m2_3a.sh`, removed after the run. Result: **12 passed**,
no teardown errors. Development was not touched.

## What is real

- Region and video preparation services, with their own logic (occurrence selection, partial results, stored reuse).
- The production provider adapter `OpenAICompatibleLearningObjectEnrichmentProvider`: the structured call and the parse
  into the enrichment model.
- The SDK, the cost-recording factory `build_recording_client` (with `AI_COST_LEDGER_MODE`, caps and prices from settings)
  and its budgeted transport.
- `SupabaseAICostLedger`: its retries, typed errors and unknown-outcome handling.
- The ledger RPCs, the charge read rule (`v3.ai_cost_call_charges`) and the work-failure RPC, on PostgreSQL, as the
  application role `service_role`.

## What is faked (and only this)

- The AI host: an HTTP responder that answers chat completions; it can return a status, a network reset, or a normal answer.
- The content stores the preparation services read (videos, transcripts, segments, existing objects).
- The enrichment step itself is the production mapping of `LLMProviderError` to `LearningObjectEnrichmentError`, not the
  full `LearningObjectEnrichmentService` (which needs dictionary and concept stores). Stored meanings are returned before
  any provider call, as the production service does.
- The PostgREST layer: the RPC is run as a named SQL call by a small adapter. Database errors keep their SQLSTATE in `code`.

## Cases

| Test | Shows |
|---|---|
| record mode settles every attempt and never refuses | one settled row per request, unscoped, actual cost; no scope created, even with a cap that would refuse |
| enforce refuses before sending and keeps the usable part | the second object refused before any send; no RPC after the stop; partial ready; one settled row |
| a refused task names its budget failure; the intent follows | cap too small for one reservation: `failed`; the work intent and region record `budget_exhausted` |
| a lost reserve answer is retried on the same id and sent once | one row; two reserve calls; one request |
| an unreachable ledger sends nothing and names the budget | zero requests; stop `unavailable`; transient `budget_unavailable`; no row |
| a provider outage is charged in full and classified as temporary | HTTP 503 recorded; actual cost unknown, charged the full reservation; `provider_temporary` |
| a lost settle that never lands is charged in full once it expires | row stays reserved; the learner's result is not failed; after expiry the read rule charges the reservation |
| a stored meaning after a refused object still counts and costs nothing | two usable (fresh and stored); one request; partial |
| fully stored meanings make no AI request and no ledger call | zero requests and zero RPCs |
| a video stopped by its budget is partial ready | video stage through the same path |
| transient failure is retried, then exhausted on the real intent | epoch 1 `pending`; epoch 3 `failed`; region follows |
| a stale claim cannot record a budget failure | `DL001`; region untouched |

## Limits

- Extraction refused by the budget is covered by unit tests (`test_budget_preparation.py`), not here.
- The full `LearningObjectEnrichmentService` (dictionary senses, concept stores) is not exercised here.
- Claims are seeded directly, not obtained through `claim_leased_content_work`.
- Python 3.12 in WSL against a 3.13 lock: no version-specific behaviour is expected from this code, but it is not proof
  for 3.13.
- Each test removes its own rows, and the teardown fails the test if any remain. A final independent count was not
  re-run after the runtime was stopped; the per-test teardown assertions are the record.
