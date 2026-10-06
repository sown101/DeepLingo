# 6B-0 architecture audit, debt and migration plan

Current reliability checkpoint2026-10-02: **6B-2F PASS; 6B-2 Async Reliability
COMPLETE — DEVELOPMENT QUALIFIED** only on sqlcckgdfxyrepqawahn.
B2-01/B2-02/A09/B2-04/B2-05 CLOSED; ADR-013 ACCEPTED. Validated retained/new
hosted evidence covers all35 F/S/C scenarios and I1–I10, including corrected F24
canonical provenance baseline,34 role denials/per-probe unchanged state and
authorized control. Independent fixture/Auth/broker/process0/shared unchanged;
fresh365 focused/1423 full passed,6 unchanged opt-in skips. No production/schema
change or staging/production/scale certification. Linux prefork2/prefetch1/single
queue/separate Beat supported; Windows-native threads unqualified. Remaining debt
classified6B-4 OPERATIONS/6B-5 SCALE-TRIGGERED/SAFE DEFER. Project-level Roadmap
Review recommended, not started. Entries below retain their dated historical scope.
[Final A–AM evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/phase2-f24-final-report-v6b2f.md).

Date: 2026-09-27. Verdict: PASS WITH DEBT for documentation/governance.
Public release is NOT certified. No production behavior, schema, migration, API or
dependency change is made. No live account/content/provider/broker operation is run.

## Reconnaissance evidence

| Area inspected | Repository evidence | Finding |
|---|---|---|
| bootstrap / router graph | backend/app/main.py; all V3 and legacy router registration | mixed mounted legacy+V3 surfaces, router-local composition, basic HTTP lifecycle logs |
| auth / dependencies | core/security.py; api/dependencies/auth.py; CurrentUser | V3 verified subject/ownership; legacy caller-user-id exception; auth-server metadata mismatch |
| domain / database models | domain/models/v3, knowledge, learner, review, semantic_assessment, application/client/execution models | validated business values mixed with persistence/HTTP contracts; no canonical V3 ORM |
| application / repositories | domain/services, repositories/v3/base and owner repositories | horizontal services with direct concrete and cross-owner adapters |
| transaction SQL | migrations 021/030/031/032/033/034; timestamped V3 security/sense/span/preparation/video-session migrations | unique authoritative judgments/application marker, CAS targets, reservation RPCs; distinct non-atomic paths |
| learner / learning loop | learner_model/relevance, planner/candidate stages, session_assembly, activity pipeline, video_learning_session | viable business boundaries; plan() still not general planner; Practice bounded content pipeline |
| assessment / state application | activity_attempt, deterministic/semantic assessment, evidence policies, mastery_update, skill_aggregation | strict grading/evidence, durable application; optional sequential fallback and old mutable Attempt path |
| review / FSRS | review candidate/context/mapping/materialization/session/policy/scheduler; fsrs_adapter; legacy vocabulary | canonical V3 FSRS isolated by adapter, wrong package layer; legacy direct FSRS violation |
| content | ingestion/resolution/spans/prepared context/library/playback/preparation/enrichment; source/factory/normalizer | global shared content, learner association, sense identity, exact immutable span, support-language readiness |
| worker / broker | core/celery.py; content dispatchers/factories; both worker files | Redis delivery, DB truth, conditional claim/retries; no transactional delivery/leases/queue separation |
| LLM / config | providers.py; prompts.py; candidate extraction/enrichment; core/config.py | generic structured Protocol with one compatible adapter; config policy, local safety checks; domain config leaks |
| test boundaries | test_v3_auth, ai_providers, assessment_application_transaction, test_v5l1_supabase_security and inventory | injected fakes and SQL-source checks; live tests opt-in; not equivalent to actual PostgreSQL concurrency proof |
| existing docs / handoffs | root/app README, F3_REVIEW_INTEGRATION, backend database/backend/product records; latest user handoff | historical records retained; root README stale; pre-hardening findings not copied as current defects |
| Flutter relationship | shared Attempt adapter, learning/review repositories and BLoCs, OccurrenceText, API/auth inventory | separate orchestration/shared renderers, JWT/raw input, server completion; process-death receipt gap |
| additional client (original 6B-0 scope) | deeplingo_web/docs/web-boundary.md; CORS code/tests | existing web/client changes preserved; active React coverage added separately in 6B-0A below, no web redesign or release certification |
| agent instructions | repository-wide AGENTS/instruction/handoff filename search | no existing AGENTS.md found before this round; three native files created |

No external agent frameworks were assumed, cloned or installed.
Existing environment-provided Supabase/Postgres skills were used read-only to guide
authority, query, transaction and scale documentation, not to change production.
The changelog markdown endpoint could not be rendered; the official HTML
[Supabase changelog](https://supabase.com/changelog) was checked instead.
Its platform notices do not establish this project's deployed PostgreSQL version.
No deployment-specific upgrade/reindex operation is authorized by this audit.

## Current vs target vs gap

| Area | Current | Target | Gap | Migration need |
|---|---|---|---|---|
| package/module organization | features legacy + horizontal domain/repository/API packages | six business-owned bounded packages | business ownership crosses filenames | 6B-1 vertical slices, not global folder move |
| domain isolation | concrete repositories/settings/provider imports, content FastAPI HTTPException, FSRS SDK in domain path | pure rules/values free of integration/transport | label domain overstates isolation | split pure rules from application orchestration and adapters |
| application layer | use cases in domain/services; factories in routers | explicit owned application commands/queries | HTTP/config/persistence mixed | move behavior-preserving orchestration behind ports |
| repository interfaces | concrete PostgREST repositories typed directly | use-case-focused persistence/read/commit ports | missing owner/consumer interfaces | extract narrow ports and retain adapter behavior |
| infrastructure adapters | db singleton, providers, content adapters, Celery spread | owner adapters + bootstrap lifecycle | vendor locations/wiring leaks | relocate incrementally, no SDK/DB replacement |
| API layer | JWT learner-safe product responses alongside foundation/proof and legacy surfaces | translation + safe projection only | old mutation/proof authority surfaces | explicit security/immutable-input remediation gate then owned routers |
| transactions | atomic application/video/review RPCs; old assembler and payload/Attempt gaps | preserve critical atomicity and explicit consistency contracts | mixed safety guarantees | 6B-1 preserve; authorized remediation/6B-2 for semantics |
| background jobs | DB status claims + default queue + bounded retries | owned commands, durable delivery/recovery | publish gap, no lease/reconciler | 6B-2, not package migration |
| LLM abstraction | LLMProvider Protocol but shared prompts/settings imports | generic transport, consuming-module ports/prompt versions | config/prompt ownership leaks | 6B-1 split ownership; no contract weakening |
| auth | V3 JWT ownership; legacy caller IDs; auth-server missing metadata | consistent verified identity/capability ports | legacy exposure and capability mismatch | priority gate; 6B-1 identity/bootstrap cleanup |
| module communication | direct service/repository sharing plus atomic RPC | narrow synchronous contracts; one effect coordinator | import/storage cycles and borrowed stores | consumer-owned ports; retain cross-owner commit adapter |
| configuration | global Settings/client singletons; release provider checks | typed config injected by bootstrap | domain env dependency; weak health/readiness | 6B-1F; separate release/ops work |
| observability | path/status/duration, safe provider classes | correlation/metrics for DB/job/AI/application | no full trace/queue/recovery SLO view | 6B-2/operations scoped task |
| testing boundaries | broad fake-based service/API suite, migration string checks, optional live smokes | per-owner pure/use-case/adapter contracts plus real integration | no dependency enforcement; fake transaction != real SQL proof | incremental tests in each slice, enforcement later not here |

## Architecture debt register

Each item is classified separately from operational availability.
MUST FIX means before major feature expansion (and relevant public exposure), not
authorization to fix it in this documentation task.

| ID / class | Current state and evidence | Risk | Target / reason | Likely phase |
|---|---|---|---|---|
| A01 CLOSED BY 6B-1B (application surface) | originally mounted caller-ID/fallback/unauthenticated mutation/AI routes; now 32 legacy handlers removed, 15 global content GETs retained | unsafe HTTP entrypoints retired; not new hosted grants/public-read/deployment certification | empty unmounted Library/Vocabulary/Dictionary/Shadowing routers; V3 declared identity fields retired; actual HTTP/OpenAPI guards | closure addendum below; no unsafe compatibility |
| A02 CLOSED BY 6B-1C (development live proof) | exact immutable-attempt migration deployed only to sqlcckgdfxyrepqawahn; trigger/constraints/RPC grants verified | actual concurrent hosted receipts, changed UPDATE 23514, unkeyed INSERT 23502 and graded snapshot preservation passed; empty historical dataset disclosed | preserve sole invoker writer and owner checks; do not infer other-environment deployment | dated 2026-09-28 live addendum; shared content hashes unchanged after cleanup |
| A03 CLOSED BY 6B-1B | Vocabulary rate_card and helper removed; sole production SDK import remains canonical FSRSAdapter | legacy caller correctness/rating cannot trigger scheduling; canonical math unchanged | accepted server Evidence -> ReviewGrade -> FSRS proposal -> existing atomic application | closure addendum below; A07 placement debt still open |
| A04 SHOULD FIX DURING 6B | domain services depend on repositories, settings, shared provider/prompts; content_ingestion imports FastAPI | business rules coupled to framework/vendor wiring | separate pure rules/application/ports; simplest module-owned vertical extraction | 6B-1A-E |
| A05 SHOULD FIX DURING 6B | v3_learner.py mixes learning/review/learner composition; models/learner.py mixes owners | hard-to-review dependencies and accidental authority broadening | owned API/use-case/value contracts, bootstrap injection | 6B-1A-F |
| A06 SHOULD FIX DURING 6B | MasteryEvidenceService directly computes/persists all owners; optional sequential fallback | future wiring may bypass atomic application | owned target-proposal contracts + one required production atomic commit port | 6B-1A-C; remove fallback separately if behavior-sensitive |
| A07 SHOULD FIX DURING 6B | FSRSAdapter resides under domain and imports SDK | vendor version bleeds into domain package | move adapter to review infrastructure, preserve exact calculations | 6B-1B |
| A08 SHOULD FIX DURING 6B | old SessionAssembler compensates REST writes; no request idempotency | stranded/partial sessions on crash/cleanup failure | explicit atomic owned assembly persistence; preserve product RPCs | document in 6B-1D, semantic fix separately scoped |
| A09 SHOULD FIX DURING 6B | ActivityPersistence compares then updates by ID without CAS | concurrent generated payload overwrite | immutable/CAS materialization plus reservation-compatible contract | targeted 6B-2 consistency work after 6B-1D |
| A10 CLOSED BY 6B-1C-R (development live proof) | real PostgreSQL idempotency and Android native process-death passed in 6B-1C; React localStorage write-back gap was isolated and corrected with strict IndexedDB write-before-POST | real same-profile browser process-stop restored Auth/original pending UUID, reconciled one Attempt; A->B isolation and unchanged graded effects passed | preserve strict transport/principal fencing; no schema weakening or new-key reconciliation | development gate PASS; no other-environment release certification; 6B-0B may be recommended but was not started |
| A11 SHOULD FIX DURING 6B | auth-server reconstructs claims without app_metadata; other modes preserve it | ingestor privileges unavailable in one valid mode; inconsistent capability testing | trusted capability adapter parity or explicit documented mode restriction | identity gate / 6B-1F |
| A12 SHOULD FIX DURING 6B | concrete cross-owner stores in review/learning/assessment; completion N+1 | cycles/query amplification and owner bypass | immutable snapshot/completion/proposal ports and bounded projections | 6B-1A-E |
| A13 SHOULD FIX DURING 6B | proof/foundation routes accept broad generation/validation/planner DTOs; safe proof response exists | contract surface harder to defend despite source checks; potential client authority confusion | inventory external callers; retain only authorized server-owned use cases or explicitly restrict proof routes | priority review then 6B-1D; no exploit claim here |
| A14 SAFE TO DEFER | sense_key migration permits legacy UUID-backed identities; historical ambiguous null spans remain excluded | not all legacy content is semantically curated/interactive | curate/backfill only with trusted evidence; never guess sense/span | future content maintenance; no automatic rewrite |
| A15 SAFE TO DEFER | general PlannerService.plan explicitly not implemented; bounded video planner works | future authors overclaim general adaptation | document coverage, separately specify broad planning before implementing | future authorized product task, not 6B-0 |
| A16 SHOULD FIX DURING 6B | legacy Neo4j health/shutdown dependency and stale root README tree | misleading readiness and obsolete architecture guidance | isolate/remove unused integration after compatibility inventory; update historical documentation context | 6B-1F; no new graph DB |
| A17 SHOULD FIX DURING 6B | global provider prompt/version file and settings in consumers | unrelated workloads evolve together, provider details drift into policy | module-owned prompts and injected runtime config with shared transport | 6B-1A/D/E/F |
| A18 POST-V1 / SCALE-TRIGGERED | no executable dependency enforcement found | regression possible after module migration | lightweight import boundary checks when packages stabilize | after initial 6B-1; no toolchain installation now |

## Operations / reliability debt register

These do not imply a canonical domain-schema defect.

| ID / class | Current state | Risk | Target / reason | Phase |
|---|---|---|---|---|
| O01 SHOULD FIX DURING 6B | DB write and Redis publication not atomic; caught failures only | pending work without task on producer death | durable delivery intent/outbox or explicit reconciler with dedup | 6B-2 |
| O02 SHOULD FIX DURING 6B | claims have no lease/claim token/recovery; task retries cover selected failures only | stranded processing after worker death; stale completion risk if naive reset | leases/fencing/recovery with bounded retries and real broker proof | 6B-2 |
| O03 MUST FIX BEFORE MAJOR FEATURE EXPANSION | free development provider/router availability; release config guards exist but no new funded gate | quota/404/timeout, no production capacity guarantee | explicit funded model/task qualification; retain strict safety gates | release/provider qualification |
| O04 SHOULD FIX DURING 6B | synchronous auth/PostgREST/LLM inside async routes; serial reads and request-budget overruns | event-loop blocking, client timeout, ambiguous writes | measured query batching and bounded I/O concurrency/budgets | 6B-2/performance after boundary preservation |
| O05 SHOULD FIX DURING 6B | default worker queue mixes transcript and AI preparation | long AI/source tasks contend | measured queue/budget separation and monitoring | 6B-2 |
| O06 MUST FIX BEFORE MAJOR FEATURE EXPANSION | historical migration ledger baseline 001-029 untracked, duplicate 030 prefix | unsafe rebuild/replay/deployment | audited baseline/provenance and forward migration procedure, no rename/replay | release DB gate |
| O07 MUST FIX BEFORE MAJOR FEATURE EXPANSION | historical Redis TLS, Auth protection and recovery/deep-link readiness debt | insecure/incomplete public deployment | environment-specific security and account-recovery gates | release operations; not verified live here |
| O08 SHOULD FIX DURING 6B | no complete trace/SLO/rate-limit/readiness contract | difficult incident attribution and unbounded expensive usage | metrics/correlation, owned admission limits, real readiness checks | 6B-2 / deployment gate |
| O09 SAFE TO DEFER | one configured support language per prepared Video; per-language enrichments preserved | global ready misunderstood as language-universal | explicit additional preparation policy only when coverage expands | separate content/language task |
| O10 POST-V1 / SCALE-TRIGGERED | no canonical app cache/sharding/partitioning/extraction requirement demonstrated | premature complexity if added without load proof | benchmark first; cache/isolate only measured bottlenecks | scale-triggered; monolith first |

## Proposed gradual 6B-1 sequence — not executed

The table is the original package-movement proposal, not the later owner-authorized
web 6B-1A/backend legacy 6B-1B task naming. A07's proposed Review move is not performed
by the new 6B-1B scope; it remains open. See dated closure addenda below.

Priority prerequisite: address A01-A03 in one explicitly scoped legacy mutation/
immutable Attempt authority gate after owner approval. Review A13 exposure in that gate;
do not opportunistically redesign all foundation endpoints.
6B-1A establishes consumer-owned interfaces that avoid waiting for every module move.

| Step | Scope / why now | Dependencies | Expected movement | Preservation strategy | Tests required | Risk |
|---|---|---|---|---|---|---|
| 6B-1A Assessment boundary | input/judgment/Evidence/application coordinator is highest authority coupling | constitution + surface gate; temporary learner/review/context bridges | deterministic/semantic rules, Attempt/Evidence/assessment values, application coordinator, ports and persistence/LLM adapters into assessment; pure learner/review rules remain owned externally | keep URLs, schema, verdict/threshold/leakage, immutable receipts, same RPC and stable IDs; facades for old imports | auth/wrong-owner, Attempt, deterministic/semantic/safety/evidence, provider, application conflict/rollback/reuse plus full backend regression; real RPC tests if changed | high; mixed mastery_update split must not duplicate effects |
| 6B-1B Review boundary | scheduling/provenance clear; replace bridges without changing selection | 1A proposal/completion/context contracts; learning materialization bridge | review values/policies/use cases/ports/repos/FSRS infrastructure; replace concrete cross-owner deps | exact FSRS inputs/config/output and opportunity/version identity; existing reservation/session SQL retained | FSRS/policy/candidate/eligibility/scoring/selection/context/mapping/materialization/session/closed-loop tests, full regression | high; review<->assessment and learning lifecycle coupling |
| 6B-1C Learner boundary | separate target computation from grading coordinator | 1A Evidence and target-proposal contracts, 1B review interface | profile/preferences/mastery/skills/relevance rules/use cases/ports/repositories | unchanged dimensions/weights/confidence/version semantics; owned language validation; same atomic commit targets | learner/language/mastery/skills/relevance and semantic/application tests, full regression | medium-high; calculations currently in mixed file |
| 6B-1D Learning boundary | reuse stable learner/review/assessment interfaces | 1A-C; content snapshot bridge | planner/candidate/session/activity pipelines/video policy/application and owned adapters | unchanged Product V1 selection, safe execution, progression, reservation integration and REST/RPC URLs; debt fixes separate | planner/candidate/assembly/generation/validation/persistence/execution, video CLOZE/session, review mapping integration; full regression and Flutter contracts | high; payload races must not be disguised by move |
| 6B-1E Content boundary | upstream extraction/identity/readiness isolated last while replacing context bridges | 1D content snapshots and identity principal; existing worker ports | content values/policies/use cases/repos/source/AI adapters/library/preparation; tasks call owned application | preserve global dedup, exact spans/sense identity, per-language enrichment, worker/status/Library behavior; no new DB | ingestion/extraction/resolution/sense/span/enrichment/library/playback/preparation/Concept tests, full regression; real broker smoke only for changed task wiring | high; global shared data and worker/source interactions |
| 6B-1F Composition/identity cleanup | assemble finished contracts and remove legacy wiring drift | all slices; privileged capability-mode decision | typed settings/verifier wiring, factories/router registration/process lifecycle into identity/bootstrap; narrow core | no undocumented URL removal, key/model defaults or CORS change; explicit compatibility inventory for Neo4j/legacy retirement | auth/config/provider-environment/CORS/API contracts + full regression; Flutter/Web relevant adapter tests; startup/shutdown proof | medium-high; process config and import side effects |

Every slice needs one owner/contract mapping, focused characterization tests and a
reviewable movement diff. Introduce minimal facades with removal criteria.
Do not relocate all models into shared/core or migrate every repository at once.
Keep critical atomic SQL adapters intact while owners propose typed targets.
Functional idempotency/CAS/outbox changes require separate authorization and tests,
not hidden inside imports. 6B-2 follows with command/job/performance reliability.

## Verification and deliverables

Canonical deliverables: five architecture documents plus this audit, eight ADRs,
root/backend/Flutter AGENTS.md. Existing historical documents are linked, not rewritten.
No major architecture-enforcement tooling is introduced.

Backend regression is run as a non-live baseline check; see the final verification
entry below for actual result. No Flutter production edit; no Flutter/device/live
provider/hosted schema smoke is claimed in 6B-0.
Scope/link/ownership checks compare new documents against inventory and runtime hashes.
The worktree contained extensive preexisting changes; they are preserved.

### Recorded verification

- `venv/Scripts/python.exe -m pytest test -q`: **1069 passed, 6 skipped,
  17 warnings in 12.13s**. An additional pytest-asyncio fixture-scope deprecation
  warning appeared at startup. Six opt-in live tests were skipped.
- Local link validation initially checked 58 local references with zero broken links;
  final checks also cover ownership/ADR structure and documentation whitespace.
- Root AGENTS.md is 195 lines, within the requested approximately 150-250 range.
- The authored edit inventory contains documentation only. Runtime source file
  timestamps show no changes during this audit; tracked production diff statistics
  remain those of the preexisting worktree. A deterministic final fingerprint covers
  397 Python/SQL/fixture/requirements/Flutter Dart files and is stable across final
  checks. An earlier aggregate used nested arrays and unstable enumeration order;
  it was discarded, not treated as before/after proof.
- Repository-wide `git diff --check` reports preexisting whitespace/line-ending
  issues in config.py, main.py and legacy mobile_app constants. These are untouched;
  this is not a clean-worktree assertion.
- No dependency-enforcement tool was installed; checks are read-only one-off
  documentation/inventory validation. No live schema/RPC concurrency or release
  capacity proof is claimed.

## Recommended next task

**6B-1 — Authority & Mutation Hardening.** Resolve or explicitly isolate A01-A03,
review proof-route exposure A13, and include web W01 identity/cache isolation and
W02 explicit completion/progress gates from the coverage addendum below. Verify
unchanged Product Flow V1 and reject wrong-owner/authority mutations. Web feature
expansion remains blocked until its MUST gates pass. This is a recommendation, not
implementation or permission to remove routes without contract inventory.
Do not start this task, Speech, external tool installation or broad module migration here.

## 6B-0A — React Web Architecture Coverage Patch

Date: 2026-09-27. Verdict: PASS WITH DEBT for documentation/governance.
This is a bounded coverage addendum; the original 6B-0 inventory, regression results,
debt and proposed migration sequence above are historical evidence, not rerun proof.

Repository roles verified: backend canonical domain authority; deeplingo_app active
Flutter mobile; deeplingo_web active React web; mobile_app read-only legacy reference.
React has feature-first Vite/strict TS/Router, TanStack read queries, Auth-only Supabase
gateway, thin V3 adapters, independent UI reducers, shared activities and web CSS.
No direct browser learner-state writer, local grading/FSRS engine, shared frontend
domain package or dependency on the other client/legacy app was found.

Canonical [frontend architecture](FRONTEND_ARCHITECTURE.md) records the inspected
flows/endpoints, equal authority map, CURRENT/TARGET/GAP, handwritten Dart/TS drift,
auth/cache/design/testing boundaries and W01-W09 debt classifications.
Root governance is minimally extended; [web AGENTS](../../deeplingo_web/AGENTS.md)
specializes it. Architecture, authority, boundaries and scaling receive narrow cross-client
corrections/links only. ADR-003 already covers clients plural; no new ADR is necessary.

W01 is a same-SPA presentation privacy/onboarding risk: module-level QueryClient,
subject-free learner keys and no auth-change clearing/cancellation. W02 is a false
terminal-state interpretation: parsed planned/null can become completed; Practice
feedback also increments a provisional local progress label. Neither proves server
privilege escalation or changes PostgreSQL state. Both MUST be fixed before web
expansion/relevant public use, not normalized by the documentation PASS.

Read-only synthetic probes (existing dependencies, TS compiled in memory, no network
or code/fixture writes) reproduced cached synthetic owner A when B queried the same
profile key, planned/null -> completed, and acceptance of a malformed dictation media
ID. This is code-path evidence, not mounted multi-account/live production E2E.
Remaining concrete web gaps include receipt/reload ambiguity, auth failures, decoder
parity, keyboard/modal/reduced-motion coverage and hooks/static-test coverage.
The inspected checkout has 13 unit/component test files; old web history's 14 is not
the current inventory. Existing live-flow records remain historical.

Verification in this coverage round:

- `npm test` in deeplingo_web: **127 passed / 13 files, 23.21s**. Two React Router
  future-flag warnings (v7 transition/splat behavior); no failed tests. No dependency
  install/upgrade was performed. Existing tests do not cover W01/W02 counterexamples.
- Three read-only synthetic probes completed as described above.
- Documentation checks cover **20 files / 87 local links**, zero broken links and
  zero documentation trailing whitespace. Four native AGENTS files inherit root
  invariants; root is **201 lines**, web is **73 lines**. Canonical documents identify
  both active clients and legacy read-only status consistently.
- A deterministic **472-file** runtime/contract/tooling fingerprint is unchanged:
  SHA-256 DE3D1739ACAB19073F770B1C547AC1C82580D6C08C0C5EB6800617D72267519E.
  It covers backend Python/SQL/fixtures/requirements, Flutter lib Dart, web source/
  tests/scripts/manifests/lock/config and web workflows. Authored edits are eight
  documentation/governance files only. Repository-wide git diff --check still reports
  preexisting whitespace/CRLF in backend config/main and legacy constants; these are
  preserved, not fixed or counted as new documentation errors.
- No full backend regression, Flutter/device test,
  web build/typecheck/browser run or live Auth/provider/DB operation is claimed here.
- No backend/React/Flutter production, API, schema, migration, config, lockfile or
  dependency change; preexisting dirty-worktree changes are preserved.
- Existing Supabase skill guided the Auth/session versus server-authorization wording;
  official getSession guidance and changelog were consulted read-only. No toolchain,
  hosted security reconfiguration or separate Supabase subsystem was introduced.

## 6B-1A closure addendum — 2026-09-27

The 6B-0/0A evidence above remains historical. **W01/W02 are now closed** by the
separately authorized web-only implementation. Principal-bound disposable cache,
request fencing and keyed workflow resets prevent old learner projections/receipts
from crossing auth transitions; public languages stays shared. Practice no longer
infers completion from null activity or increments server progress after feedback.
Only explicit consistent server terminal status completes it; retry retains the
existing server session and /next contract.

New baseline tests reproduced eight failures before the fix. Verification after:
35 focused tests; 157 complete Vitest tests / 17 files; 12 deterministic browser
cases; typecheck, production build, exposure audit and 115 KiB budget all pass.
Browser A/logout/B and completion tests intercept synthetic Auth/API responses;
they are not a new live hosted authorization/provider certification.
Backend/Flutter runtime contracts remain unchanged; no backend hardening, DB/API,
dependency, lint-stack or broader frontend work is included.
W03-W09 remain separately scoped (W05/W07 have only the W01-required portions
addressed). See [6B-1A record](../../deeplingo_web/docs/web-authority-hardening-v6b1a.md)
and updated [frontend debt register](FRONTEND_ARCHITECTURE.md).

## 6B-1B closure addendum — 2026-09-27

Verdict: **PASS WITH DEBT**. A01/A03 are closed at the backend application surface.
The [detailed 47-route inventory and proof](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/legacy-authority-surface-v6b1b.md)
records identity/effects, active-client use, classification and compatibility per route.
32 legacy handlers removed; 15 public global-content GETs retained. Four retired
routers are empty and unmounted. No active Flutter V2/React legacy dependency was
found; read-only mobile_app history does not authorize unsafe compatibility.

Declared V3 query user_id compatibility is removed on three operations (presence
422, including same-owner/empty/repeated values); the safe no-ID contract uses
CurrentUser.id. V3 global ingestion removes its unused user_id and forbids extras,
retaining trusted app_metadata ingestor checks. Existing resource ownership chains
remain; tests verify wrong-owner Library retry/Attempt assessment cannot mutate or
dispatch. VocabularyService.rate_card/helper removed; FSRSAdapter is the sole
production SDK owner. Trusted assessment, not client correctness/rating, controls
ReviewGrade; reuse yields one durable ReviewState transition/Event/application.
Repeated proposal calculation is not a repeated committed effect.

Verification:

- Baseline full: **1069 passed, 6 skipped, 17 warnings**. Two static baseline probes
  reproduced mounted unsafe routes and a second FSRS SDK owner before removal.
- Changed endpoint focus: **122 passed**; expanded focus: **385 passed / 13 files**.
- Full after: **1162 passed, 6 skipped, 16 warnings (14.19s)**; 93 new cases.
  Existing Pydantic/gotrue/FastAPI and pytest-asyncio startup deprecations remain.
- Route-table/OpenAPI, all 32 retired routes with/without Auth, alternate-mount,
  query variants, real V3 router/service identity/ownership and canonical atomic
  application tests pass. Changed compatibility tests now assert retirement.
- Protected **236-file** before/after fingerprint unchanged:
  BD9AD38626B5CC949D1DB4CD5E29BBE04CF0C6760C55EE3F7626C3888E4B9D9B.
  Active frontend source/E2E, SQL, requirements/config/security/DB and canonical
  Attempt/assessment/scheduling implementations are unchanged.
- No live Auth/provider/DB mutation, migration/RPC/schema, dependency or frontend
  change. Six opt-in live tests stayed skipped. Disposable hosted fixtures/guarded
  cleanup were not established in this round; deterministic changed-gate proof is
  not fresh RLS/concurrency or Android/browser certification. Dirty work preserved.

A02/A10 remain OPEN for **6B-1C — Immutable Attempt Submission & Idempotent
Reconciliation**, not begun. A06 sequential fallback, A07 adapter placement, A09
materialization CAS, A11 verifier metadata parity, A13 broad proof contracts and
operational/frontend debt remain separately scoped. Canonical FSRS calculations,
semantic safety, grading/evidence thresholds and atomic RPC semantics were not
changed. This closure is not full public-release readiness.

## 6B-1C implementation addendum — 2026-09-27

Verdict: **BLOCKED on authorized live migration/proof**, not a failing local regression. [6B-1C implementation and unexecuted live gates](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/immutable-attempt-reconciliation-v6b1c.md) and [ADR-009](adr/009-immutable-attempt-submission.md) record the owner-approved transport change. A02/A10 and 6A-8 Attempt-timeout debt are **OPEN** until their actual persisted/concurrent/restart gates pass. Docker PostgreSQL is unavailable; no hosted DDL, learner creation or cleanup has been performed in this round. Backend 1187 passed/6 skipped; Flutter 217 passed/analyze clean; React 166 passed/typecheck/build clean and five affected synthetic Playwright gates passed. These results do not certify a live DB or Android restart. A09/outbox/Celery/provider/W04 and unrelated debts remain separate. Do not start or recommend 6B-0B as the next phase before these gates close.


## 6B-1C authorized live addendum — 2026-09-28

Verdict: **PASS WITH OPEN DEBT**. [Exact live evidence and cleanup](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/immutable-attempt-reconciliation-v6b1c.md) and its redacted JSON audit supersede the pending-deployment status of the historical implementation addendum. Only development **sqlcckgdfxyrepqawahn** received the reviewed SQL (unchanged SHA256; hosted/source version mapping documented). Independent concurrent real requests passed identical-key reuse and conflicting-key rejection. Graded replay preserved Attempt/Assessment/application/Event/FSRS snapshots. Actual Android native-plugin harness force-stopped/relaunched the process (10446 -> 10518), restarted its owned backend, restored same-user pending and reconciled the original UUID to one Attempt. Both clients' real principal isolation passed; React hosted reload passed. Three disposable learners and all owned rows/Auth were cleaned, shared content row hashes unchanged.

**A02 CLOSED; Android 6A-8 ambiguous timeout CLOSED; A10 OPEN**: React whole-browser process-stop restoration was not certified and its cause remains undetermined. Native adapter/process proof is not claimed as a complete production-UI E2E; browser reload is not called process death. Backend 43 focused / 1187 full passed (6 skipped); Flutter 12 focused / 217 full passed/analyze clean; React 25 focused / 166 full and 14 deterministic browser tests passed, quality/build gates clean. No production source/schema weakening, other-project DDL, A09/outbox/Celery/Speech/observability or external-agent work was added. Do not advance to 6B-0B until A10 is resolved.

## 6B-1C-R React browser-process restart closure — 2026-09-28

The preceding 6B-1C paragraph is a dated historical checkpoint. [Current 6B-1C-R diagnosis, live proof and cleanup](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/react-browser-restart-v6b1cr.md) isolated the localStorage crash write-back gap with same-profile Chromium controls. React now awaits strict IndexedDB completion before Attempt POST; the backend/schema/accepted ADR-009 contract did not change. Real hosted development `sqlcckgdfxyrepqawahn` Practice committed-response-loss + browser process restart preserved Auth and the original UUID, reconciled exactly one Attempt, completed one Assessment/application/Event without a second FSRS transition, and cleared pending. Another actual browser restart followed by A logout/B login preserved principal isolation. Two disposable learners and their owned rows/Auth were cleaned; independent hosted SQL returned all learner-effect tables to zero and shared content fingerprints were unchanged.

**A02 CLOSED; Android 6A-8 CLOSED; A10 CLOSED on development evidence.** No staging/production deployment, arbitrary device power-loss guarantee, separate hosted Review process-stop fixture or full Android UI E2E is implied. 6B-0B may be recommended but was not started.

## 6B-2A async reliability reconnaissance — 2026-09-29

The preceding dated checkpoints remain historical. The canonical
[async reliability audit](ASYNC_RELIABILITY.md) inventories mounted and dormant
Celery paths, exact DB-to-broker gaps, processing claims, stranded states,
idempotency limits, F1-F8 failure windows and a proposed content-owned durable
intent plus reconciler sequence. This is **audit/design only**: no outbox,
lease, queue, Celery configuration, schema, runtime or hosted mutation was
made. Focused existing tests: **126 passed**; no real broker crash proof is
claimed. O01/O02 remain open and public-release blockers until separately
authorized implementation/live proof; A09 remains an independent synchronous
materialization CAS debt. A02/A10 and Android 6A-8 remain closed on their
previously stated development evidence. ADR-008 is unchanged; proposed
delivery mechanics are not yet an accepted ADR-010.

## 6B-2B durable Content intent — 2026-09-29 local checkpoint

The [implementation record](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/durable-content-work-intents-v6b2b.md)
and [async reliability update](ASYNC_RELIABILITY.md) describe the local
PostgreSQL intent/admission/handoff migration, intent-ID Celery messages,
after-commit dispatcher, and bounded scheduled reconciler. Focused tests and
full backend regression pass locally (1197 passed, 6 skipped, 16 warnings).
No hosted migration, real PostgreSQL concurrency, Redis/Celery failure proof,
or fixture cleanup occurred; therefore **O01/B2-01 remains OPEN**. Worker
lease/fencing/recovery is not implemented; **O02/B2-02 remains OPEN**. ADR-010
is deferred pending live proof. This checkpoint does not alter A09 or client
authority.

## 6B-2B authorized development live closure — 2026-09-30

The earlier local/preflight checkpoints are historical. The exact reviewed
migration was applied only to development `sqlcckgdfxyrepqawahn`; hosted history
is `20260930023920 / durable_content_work_intents_v6b2b`, source SHA256
`0eb4e285038d7fad8ad60fd980fdfe54a7a8ab3cbd1c4cc1c2a6b984808aa663`.
[Live report and evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/durable-content-work-intents-live-report-v6b2b.md)
show safe quiet-broker cutover, real concurrent admission/rollback, real Beat
recovery of both publication gaps, API process exit after publish before ACK,
two task IDs/one successful claim, grants/ownership/constraints, and independent
cleanup. All historical content/Library fingerprints match before migration.
Six disposable learners, eighteen exclusive Videos across three attempts,
and three exclusive Concepts were removed. Four exact retry receipts from
failed transport-diagnostic attempts were restored and drained to not_claimed;
no queue purge or visibility/ack policy change occurred. No unrelated service
was stopped. Source/AI fixtures were deterministic; provider qualification and
arbitrary threaded-worker safety are not certified.

**O01/B2-01 CLOSED on development evidence; O02/B2-02 OPEN.**
[ADR-010](adr/010-durable-content-work-delivery.md) adopts durable Content delivery.
Post-proof tests: **148 focused/authority passed; 1197 full passed, 6 skipped,
16 warnings**. No frontend production code changed. A09, worker-death recovery,
capacity/TLS/queue isolation and unrelated debts remain separate. 6B-2C is
recommended but not begun.

## 6B-2D current checkpoint (2026-10-01)

**A09 CLOSED on authorized development sqlcckgdfxyrepqawahn.** The original
activity read/compare/unconditional UPDATE race was reproduced before patch.
Reviewed migration 20261001090000 (SHA256 f46671dcfc680399d0b4dc249839e9d2de83431e530624ec0bd2658d0a10ae04)
was applied unchanged; hosted history 20261001033203. Real independent API-process
X/Y and X=X races converged PERSISTED/REUSED on one canonical row. Before/after
CAS process death, committed HTTP-response loss, new-process reuse, actual Practice,
Review committed-before-activation recovery with zero new provider calls, immutability,
permissions/ownership and malformed readback passed. Fixture rows/Auth users removed;
shared fingerprints and eight historical activities unchanged. Fresh focused 393
passed; full backend 1253 passed, 6 skipped, 16 warnings. No frontend or queue mutation.
No other environment certified. [Dated A-AK report/evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/activity-materialization-live-report-v6b2d.md).

The preceding 6B-2B entry is historical: **B2-01 and B2-02 remain CLOSED** on
[6B-2C development evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-worker-lease-fencing-report-v6b2c.md),
not reopened or expanded by this synchronous task. No 6B-2E implementation is
authorized. Recommended next task: 6B-2E Retry / Poison / Queue / Backpressure;
recommended only, not started here. Broader B2-03 through B2-07 debts remain scoped.

## 6B-2E current checkpoint (2026-10-01)

The preceding 2D next-step restriction is historical: owner requested 2E local
implementation, now **BLOCKED AT LIVE GATE**. Typed finite same-generation retries,
DB due-time/failure policy and cap-50 admission migration prepared; single queue
retained with concurrency 2/prefetch 1. No hosted read/write, Redis operation,
service startup, fixture or migration apply in this round. New owner authorization
required; no earlier approval reused. Fresh 319 focused passed; full 1294 passed,
6 opt-in live-provider skips, 16 warnings. No frontend change or new dependencies.
B2-04 OPEN; B2-01/B2-02/A09 prior development closures preserved, not extended.
[Exact A–AU report](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-retry-policy-report-v6b2e.md),
[cutover/proof/cleanup plan](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-retry-policy-runbook-v6b2e.md)
and [proposed ADR-012](adr/012-bounded-content-retry-policy.md). SQL not locally
compiled; real DB/Redis/process and security gates remain pending. 6B-2F not begun.

## 6B-2E authorized hosted attempt — BLOCKED (2026-10-01)

New owner approval received for exact original source hash, development only.
Preflight passed: prerequisites, no active/running work, verified development Redis,
empty queue/unacked and no existing workers. Unchanged migration failed SQLSTATE
42601 while compiling claim_leased_content_work. Read-only rollback proof: no 2E
history, four new columns or new RPC; old RPC hashes and shared-content fingerprints
unchanged. Zero fixture rows/proof processes; no purge, deletion or SQL hotfix.
[Exact error/evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-retry-policy-live-report-v6b2e.md).
Fresh 208 focused passed; full 1294 passed, 6 skipped, 16 warnings. Python green
does not prove SQL compile. B2-04 OPEN, ADR-012 PROPOSED; prior B2-01/B2-02/A09
development closures retained. Next: separately reviewed corrective artifact with
actual PostgreSQL compile coverage and exact-hash approval. Do not begin 6B-2F.

## 6B-2E-C isolated correction — READY FOR HOSTED RE-APPLY (2026-10-01)

Exact parser defect reproduced: unparenthesized CASE arm THEN prematurely ends
PL/pgSQL IF expression. Three parenthesis corrections, strict prerequisite/rolled-back
state guards, self-contained new artifact; original reviewed file/hash preserved.
New file 20261001115831_content_retry_policy_v6b2e_corrective.sql, SHA256
2bd8da6abc2ea2cb8fb2801a56e3b232dbbed343d487faf3177dabd86ec962a7.
Real isolated PostgreSQL 16.15 compile/behavior/races/grants PASS; fixture is not full
Supabase/Celery qualification. Task cluster/binaries removed. Fresh 212 focused;
full 1298 passed, 6 skipped, 16 warnings. No production code or hosted mutation;
read-only current hosted schema/RPC/shared-content hashes match rollback evidence.
[A–AA report/evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-retry-corrective-report-v6b2e.md).
B2-04 OPEN; ADR-012 PROPOSED; B2-01/B2-02/A09 prior closures preserved.
Next: new explicit exact-file/hash development approval and resume 2E live gates.
Never replay original failed migration/both files or unfiltered db push; no 6B-2F.

## 6B-2E corrective hosted apply/live resume — BLOCKED (2026-10-01)

Owner authorized only corrective SHA256 2bd8da6abc2ea2cb8fb2801a56e3b232dbbed343d487faf3177dabd86ec962a7
on development sqlcckgdfxyrepqawahn. Applied unchanged; hosted history version
20261001053159. Original failed migration was not replayed. Schema/RPC/grants/RLS
verified, actual hosted anon/authenticated writes and service old writer denied.
Conversation interruption left one durable transient retry; resumed real Worker/Beat
completed the SAME transcript intent generation1 epoch1->2 and preparation normally.
Repeated cap setup then hit a 40s API admission ReadTimeout. Stopped without hotfix.
Final cap/exhaustion/poison/explicit-retry/retry-worker-loss matrix is not certified.
Manifest DB/Auth fixtures removed, shared full-row fingerprints unchanged; direct
post-cleanup Redis PING timed out (5s), so queued/unacked residue remains UNVERIFIED.
Fresh 216 focused; full 1298 passed, 6 skipped, 16 warnings. B2-04 OPEN and ADR-012
PROPOSED; B2-01/B2-02/A09 prior development closures retained. No 6B-2F.
[Current evidence and exact blocker](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/content-retry-corrective-hosted-live-report-v6b2e.md).
Next: diagnose admission/broker reachability and resume remaining proofs with owner
direction, NOT migration replay (corrective is already deployed).

## 6B-2E-R diagnosis / remaining qualification — PASS WITH DEBT (2026-10-01)

Supersedes the interrupted checkpoint above. Actual admission RPC committed before
client timeout; measured broker wait and subsequent Supabase DNS/response-projection
500 distinguish producer defect from intermittent infrastructure failure. Isolated
default2s producer per-I/O bounds added without global consumer/policy/schema changes.
Same development Redis recovered; actual Worker/Beat inspection and tick passed.
All remaining hosted cap/retry/exhaustion/poison/explicit-retry/worker-loss gates PASS.
Manifest DB/Auth and queued/unacked test residue0; shared fingerprints/historical
learner effects unchanged. Fresh post-cleanup245 focused; full1311 passed,6 skipped,
16 warnings. B2-04 CLOSED on sqlcckgdfxyrepqawahn; ADR-012 ACCEPTED scoped policy.
B2-01/B2-02/A09 preserved CLOSED. Whole HTTP/DNS/DB bounds, network operations and
hard-limit pool/combined fault certification remain debt. No 6B-2F implementation.
[Current A–J evidence report](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/admission-redis-recovery-report-v6b2er.md).

## 6B-2F historical threads live certification — BLOCKED (2026-10-01)

Mandatory P1 PASS/P2 FAIL on current single-queue threads/concurrency2/prefetch1.
All slots blocked after real hosted claims; proof-message hard10s did not terminate
threads. Actual Beat publishes twice but recovery stays reserved/unexecuted;
expired running work and accepted pending epoch0 remain stranded. **B2-05 OPEN:
CONFIRMED ASYNC RELEASE BLOCKER. NOT COMPLETE — all-slot threads starvation
prevents automatic recovery.** F01–F24/S01–S05 not run after stop rule.
No production code/schema/topology fix, migration or next phase. Only scoped
harness/tests/evidence added. Independent fixture DB/Auth/Redis0, shared fingerprints
unchanged. Fresh post-cleanup269 focused; full1335 passed,6 opt-in skips,16 warnings.
B2-01/B2-02/A09/B2-04 remain CLOSED for prior authorized scoped development proof,
not full-slot liveness. Candidate corrective choices require separate owner review.
[Exact A–AL evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/async-certification-live-report-v6b2f.md).
