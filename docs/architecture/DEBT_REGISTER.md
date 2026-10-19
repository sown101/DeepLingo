# Known debt register

Current status of every architecture (A), operations (O) and async-reliability (B2)
debt item, as of 2026-10-16 (A23 and A24 added 2026-10-19; O12 updated; other rows as of the 2026-10-11 first cloud deployment and product-vision review). React web items (W01–W09) are tracked in
[frontend architecture](FRONTEND_ARCHITECTURE.md#react-debt-register).

"CLOSED (dev)" means closed with real evidence **only** on the authorized Supabase
development project `sqlcckgdfxyrepqawahn`; no staging/production deployment or
public-release readiness is implied. Evidence for historical closures lives in git
history; the original 6B-0 audit (2026-09-27) with its full reasoning is
[preserved at commit 12eeee3](https://github.com/sown101/DeepLingo/blob/12eeee3/docs/architecture/AUDIT_6B0.md).

Classes: **MUST** fix before major feature expansion or public exposure; **SHOULD**
fix when the area is next touched; **DEFER** safe to postpone; **SCALE** only when a
measured trigger appears.

## Architecture

| ID | Status | Current state | Next step |
|---|---|---|---|
| A01 | CLOSED | Caller-ID/fallback/unauthenticated legacy routes retired (6B-1B); all legacy routers and `features/*` deleted (ADR-015). | — |
| A02 | CLOSED (dev) | Immutable UUID-keyed Attempt submission via the sole `create_or_reconcile_attempt` RPC ([ADR-009](adr/009-immutable-attempt-submission.md)). | Deploy and verify per environment. |
| A03 | CLOSED | Legacy vocabulary FSRS/rating path removed; only `FSRSAdapter` calls the FSRS SDK. | — |
| A04 | CLOSED | Domain/application purity enforced by import-linter (ADR-015). | — |
| A05 | CLOSED | Mixed routers/models split per owning module (ADR-015). | — |
| A06 | SHOULD (partial) | Learner owns mastery/skill target computation as pure functions; assessment coordinates the atomic application RPC. `MasteryEvidenceService` still keeps a non-atomic fallback branch used when no application store is wired (tests only; production wiring always supplies it). | Remove the fallback in a separately scoped, behavior-sensitive task. |
| A07 | CLOSED | `FSRSAdapter` is review infrastructure behind the `SchedulingAlgorithm` port. | — |
| A08 | CLOSED | Non-atomic `SessionAssembler` proof path retired (Beta-0/A13); Practice uses the atomic start-or-resume RPC. | — |
| A09 | CLOSED (dev) | Activity payload materialization uses CAS + canonical winner readback (6B-2D). | Deploy and verify per environment. |
| A10 | CLOSED (dev) | React/Flutter durable pending-Attempt recovery proven across process death (6B-1C, 6B-1C-R). | — |
| A11 | SHOULD | Auth-server verification mode rebuilds claims without `app_metadata`, so trusted-ingestor authorization fails closed in that mode. | Capability parity or a documented mode restriction. |
| A12 | SHOULD (partial) | Cross-owner concrete repositories replaced by consumer-owned ports (ADR-015). Review session completion still issues per-activity Attempt/Assessment/application reads (N+1). | Bounded completion projection. |
| A13 | CLOSED | Broad proof/foundation generation/validation/planner routes retired (Beta-0/A13). | — |
| A14 | DEFER | Legacy UUID-backed sense keys and ambiguous null-span occurrences remain excluded, not curated. | Curate only with trusted evidence; never guess sense or span. |
| A15 | DEFER | General `PlannerService.plan` is intentionally unimplemented; bounded video Practice planning works. | Separate product specification first. |
| A16 | CLOSED | Neo4j integration deleted; stale root README replaced. | — |
| A17 | CLOSED | Prompts/versions live in each consuming module; retry/limit configuration is injected by wiring. | — |
| A18 | CLOSED | Executable dependency enforcement: `backend/.importlinter`, run in the test suite. | — |
| A19 | MUST | Partly addressed 2026-10-11 (development only): dictionaries loaded and enrichment selects a `sense_id` (see [ADR-017](adr/017-dictionary-grounded-meanings.md) status). Items prepared before v2 still carry free LLM meanings; the Concept sheet (web and Flutter) now labels unverified meanings and credits dictionary senses (2026-10-11), but practice activities and learned-item lists still show meanings without provenance; recorded `dictionary_review` mismatches have no review tool; coverage is unmeasured. | Measure coverage, re-prepare existing videos, client provenance/attribution, review tooling. |
| A20 | SHOULD | Partly addressed 2026-10-11: extraction prompt `candidate_extraction_v5_learner_value` (now v6, which selects grammar from the ADR-019 catalogue) requires a `learning_unit` label (only `reusable` is kept; names, titles, free combinations and filler are dropped), asks for grammar patterns, and forbids extra fields; preparation enriches at most two occurrences per Concept per video; English difficulty uses the CEFR-J headword level when a dictionary sense is chosen. Trial on two videos: English 23 to 13 items, Chinese 34 to 19, names and titles gone, first grammar pattern. Remaining: some talk about the video itself ("transcript", "worksheet") and free combinations (非常忙) still pass; no learner-level filter (target level is an open product question); no HSK word list loaded yet (ADR-019 accepts the GF 0025-2021 word-to-level mapping, 2026-10-15); learning objects created by earlier preparations stay in the database and are reused on re-preparation. | Learner-level selection after the product decision; HSK list import (ADR-019 phase 1); cleanup plan for stale objects. |
| A21 | SHOULD (partial) | Video-level preparation still covers only the first `AI_PREPARATION_MAX_SEGMENTS` (20) segments. Since 2026-10-19 (M1 S2, code and development database only, not deployed) a learner's study region anywhere in the video is prepared on request through the `region_preparation` stage; no live provider run has measured its cost yet. | Measure region cost on development (needs owner approval for live Gemini calls), then decide the Video-level default. |
| A22 | SHOULD | Handwritten TS/Dart decoders drift from backend JSON: `/next` is served with `exclude_none`, so null `reason`/`learning_object_id` were omitted and the web rejected every Practice activity (fixed 2026-10-11 in the web decoder). Same class as W04/W09. | Backend-emitted response fixtures consumed by web and Flutter parity tests. |
| A24 | MUST | Example practice (ADR-020 section 7) stores its MCQ answer key as the meaning text (`correct_option: "<gloss>"`), while the grading contract compares the submitted option index (`selected_option: <int>`, enforced by Attempt validation and sent by web and Flutter) with `correct_option`; the unit test grades a text answer the real flow can never send. In the real flow every "Practise a word" answer is graded wrong, so its Evidence, mastery and first ReviewState are wrong. Found 2026-10-19 while building Quick review (which stores the index). | Fix the key to an index in its own task, decide how to treat Attempts already graded this way, add an end-to-end grading test. |
| A25 | SHOULD (code done 2026-10-19, `3112b04`; migration not applied) | `v3.create_or_reconcile_attempt` locks the activity row but does not check its status; only the Python execution check before it does. An answer that passes that check and then loses the row lock to "Bỏ mục này" is stored on a `skipped` Quick review question (proven on development in a rolled-back transaction, 2026-10-19). Assessment refuses non-`active` activities, so no Evidence or FSRS change follows, but the Attempt stays unassessed; when the skip wins first, the submit answers `422 malformed_persisted_payload` instead of a "question closed" code. **Fix in code:** migration `20261020120000_attempt_activity_closed_a25` makes the RPC read the status under its row lock and raise `activity_closed` for a new Attempt on a non-`active` activity (an existing `submission_id` still reconciles; ownership is still checked first); the execution check reports a skipped activity as `activity_closed`; submit and execute answer `409 activity_closed`; web Quick review drops the pending answer and moves on. Local tests only. | Owner approval, then apply the migration on development `sqlcckgdfxyrepqawahn` and rerun the skip/answer race there (either order with the backend deploy is safe; with the migration first, the old backend answers that race with 503 instead of 409 until the new backend is live); close as CLOSED (dev) on that evidence. |
| A23 | DEFER | ConceptMastery `overall` averages six dimensions that start at 0, so an unassessed dimension counts like a failed one; with weight 1 the first correct Evidence on a dimension only reaches 0.5, and one `sample_count` is shared by every dimension. For a profile starting from 0 whose `speaking` is never updated (no path updates it), `overall` peaks near 0.833, below the 0.85 `mastered` threshold (`learner/domain/targets.py`). Found 2026-10-19; M1 flows neither write nor read mastery ([STATUS](../product/STATUS.md)). | Policy change in its own task, with a plan for existing rows, before any feature reads mastery as competence. |

## Operations

| ID | Status | Current state | Next step |
|---|---|---|---|
| O01 | CLOSED (dev) | Durable Content work intents + reconciler ([ADR-010](adr/010-durable-content-work-delivery.md)); same as B2-01. | Per-environment cutover. |
| O02 | CLOSED (dev) | Worker lease/fencing/expired-claim recovery ([ADR-011](adr/011-content-worker-lease-fencing.md)); same as B2-02. | Per-environment cutover. |
| O03 | MUST | A funded Gemini key is in use, but every workload is still classified `development_only`; only transcription has a benchmark (ADR-016). The cloud deployment therefore runs `ENVIRONMENT=development`. | Qualify explicit funded models per workload per [AI provider policy](AI_PROVIDER_POLICY.md). |
| O04 | SHOULD | Async routes call synchronous auth/PostgREST/LLM code; some flows issue serial reads and can exceed client budgets. | Measured batching and bounded offloading (see [scaling](SCALING_STRATEGY.md)). |
| O05 | SCALE | One Celery queue for transcript and AI preparation; same as B2-07. | Split only on measured contention. |
| O06 | MUST | Hosted migration ledger does not contain local migrations 001–029; duplicate `030` prefix. | Audited baseline/forward procedure; see [runbook](../runbooks/supabase-security-and-migration-ledger.md). Never replay. |
| O07 | MUST | Security review 2026-10-17: Redis and the API port stay on the internal Compose network; port 443 is open to `0.0.0.0/0` (not owner IPs) and Supabase sign-up is disabled (`disable_signup=true`, no anonymous sign-in). Supabase leaked-password protection is off (SEC-08), account recovery/deep links are not verified end to end, and an unused RDP (3389) firewall rule open to the Internet remains. Caddy now caps bodies at 4 MB and sends HSTS/nosniff; containers have `pids_limit` but no memory limit. Deployed 2026-10-17 as backend image `rev21` (commit `c54c28a`) for api, worker and beat, with the new Caddyfile; live checks: `/health` 200, unauthenticated protected GET 401, 3.3 MB and 5 MB unauthenticated uploads 413, PATCH/DELETE preflight from the web origin 200, HSTS and nosniff present, no `Server` header. Redeployed 2026-10-18 as `rev22` (commit `93fb2dd`, SEC-07 follow-up: log tracebacks keep messages only for app and builtin exceptions) for api, worker and beat, Caddy unchanged; live checks: `/health` 200, unauthenticated protected GET 401, DELETE preflight from the web origin 200, HSTS and nosniff present. | Enable leaked-password protection; verify recovery; drop the RDP rule; set memory limits from measured usage. |
| O08 | SHOULD | Request lifecycle logs and provider failure categories exist; no tracing/metrics/SLOs; rate limiting only on speaking endpoints; `/health` is not a readiness check. | Correlation IDs, metrics, per-use-case limits, real readiness. |
| O09 | DEFER | One configured support language per prepared Video. | Explicit additional-language preparation policy when needed. |
| O10 | SCALE | No cache/sharding/extraction need demonstrated. | Benchmark first. |
| O11 | CLOSED | Shared sync HTTP/2 Supabase connections failed concurrent reads (`ReadError [Errno 11]`, 36–46% in a 16-thread probe). supabase 2.29 + an explicit HTTP/1.1 pool and per-schema PostgREST clients; unqualified RPCs default to `v3`. | Re-run the probe after future supabase upgrades. |
| O12 | CLOSED (dev) | Per-learner new-video budget (2026-10-16): importing a video that is not yet fully prepared spends one slot of `NEW_VIDEO_IMPORT_LIMIT` (default 5) per rolling `NEW_VIDEO_IMPORT_WINDOW_HOURS` (default 24). The ledger `v3.learner_new_video_imports` and `v3.charge_new_video_import` count under a per-learner advisory lock; a learner pays once per video (re-import and retry are free) and prepared videos are never charged. Over the limit: `429 new_video_budget_exhausted` with `Retry-After`, nothing admitted. Import requests are also limited to 30 per hour per learner (`import_rate_limited`; in-process, not shared across workers). Verified on the development database in a rolled-back transaction. | Choose the production numbers with the cost data from O03; a trusted-ingestor bypass is not built; the request limiter is per process. |
| O13 | SHOULD | A transcription retry re-transcribes every clip, so clips that already succeeded are billed again. | Persist or reuse successful clip results within a generation. |
| O14 | SHOULD | Two backend tests pass only because pydantic-settings reads `GEMINI_API_KEY` from a local `.env`; a clean container fails them. | Inject explicit test settings. |
| O15 | SHOULD | Transcription via YouTube captions is blocked from cloud egress; Gemini transcription is accepted only for English and Chinese (Japanese/Korean need a benchmark) and has no caption-first path. Using YouTube content at scale carries terms-of-service risk. | Caption-first with explicit Gemini fallback (ADR-016 revision); owner ToS review. |
| O16 | SHOULD | Web dev toolchain advisories (2026-10-17 `npm audit`): vitest 2 / tinypool (critical), vite 5 / esbuild (high/moderate), react-router 6 (moderate, SSR-only paths). The deployed site is a static bundle and none of these run in it; fixes need major upgrades (vite 8, vitest 5, react-router 7). | Upgrade the toolchain in its own task with web tests, build and browser gates. |

## Async reliability (Content worker)

See [async reliability](ASYNC_RELIABILITY.md) for the current model.

| ID | Status | Current state |
|---|---|---|
| B2-01 | CLOSED (dev) | Atomic admission/handoff with durable intents and reconciler republication (ADR-010). |
| B2-02 | CLOSED (dev) | Claim token/epoch lease, fenced effects, expired-running recovery (ADR-011). |
| B2-03 | SHOULD | Fenced async occurrence allocation/enrichment proven; broader synchronous content concurrency and partial visibility not certified. |
| B2-04 | CLOSED (dev) | Bounded claim budgets, typed retry/backoff, poison termination, 50-intent admission cap (ADR-012). |
| B2-05 | CLOSED (dev) | Linux Celery prefork topology with child hard-kill replacement (ADR-013). Windows threads are not reliability-qualified. |
| B2-06 | CLOSED | Dormant legacy `video_processor` tasks deleted (ADR-015); workers register only the `deeplingo.*` Content tasks (four since M1 S2 added `deeplingo.prepare_video_region`). |
| B2-07 | SCALE | Single queue, concurrency 2/prefetch 1 and cap 50 are safety policy, not measured capacity. |
