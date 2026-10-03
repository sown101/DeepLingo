# Adaptive Learning Core V1 — Final Architecture & Product Audit

> Historical audit snapshot. Its OpenCode runtime references are superseded
> by [the current provider policy](semantic-provider-environment-policy-v5l2.md);
> OpenCode remains a coding tool only.

Date: 2026-09-21  
Scope: non-speech Adaptive Learning Core V1  
Audit method: direct code and migration inspection, focused automated tests, full regression, and the authenticated Android/hosted-Supabase runtime evidence from 5L-3

## Executive decision

The audit itself **passes with debt**, but Adaptive Learning Core V1 should **not yet be frozen**. One narrow domain-integrity defect must be corrected first: persisted `Concept` identity is keyed by `(language_code, type, normalized_text)`. The resolver therefore treats normalized surface form as semantic identity and cannot represent two same-language, same-type senses such as financial *bank* and river *bank* as separate Concepts. Existing semantic activity rubrics are occurrence- and context-specific after distinct Concept IDs exist, but the production resolution path cannot reliably create those distinct IDs. That can merge mastery and review history across senses.

This is a **small fix required**, not a reason to redesign the adaptive loop. The authenticated five-mode review loop, transactional assessment application, JWT authority boundary, database security baseline, and learner-safe Flutter execution contract are coherent and proven. After sense identity is hardened and covered through the real repository/schema path, the next feature phase should be `5M-1 — Speech Infrastructure Reconnaissance`.

No production code, database migration, or Flutter production file was changed by this audit.

## A. Audit verdict

**PASS WITH DEBT.** The audit found a trustworthy, closed review-centric adaptive loop and one pre-freeze Concept identity defect. It also found expected product/operations debt that prevents public launch but does not call for broad architectural rework.

## B. Adaptive Learning Core V1 freeze decision

**DO NOT FREEZE.** Resolve the P1 sense-identity defect first. The target after that fix is **FREEZE WITH DEBT**.

## C. North Star coverage

| North Star step | Classification | Evidence and boundary |
|---|---|---|
| Real content | IMPLEMENTED WITH DEBT | `ContentIngestionService` persists provider video metadata, transcript, normalized segments, optional translations, and romanizations. Automated coverage exists; 5L-3 used a trusted seeded real-media fixture rather than proving live ingestion. |
| Understand content | IMPLEMENTED WITH DEBT | Structured candidate extraction and enrichment are implemented and tested. Provider quality/latency and translated-track sequence alignment remain debt. |
| Extract LearningObjects | IMPLEMENTED WITH DEBT | Candidate resolution persists DictionaryEntry, Concept, and occurrence-specific LearningObject. Concept sense identity is not persistence-safe. |
| Understand learner | IMPLEMENTED | JWT-owned language profile, ConceptMastery, and LearnerSkillState are implemented and tested; 5L-3 proved five non-speech evidence dimensions in hosted state. |
| Select what matters | IMPLEMENTED WITH DEBT | Review eligibility/scoring/selection is complete and runtime-proven. New-learning selection is only complete for one explicitly supplied LearningObject. |
| Create learning session | IMPLEMENTED WITH DEBT | Review session orchestration is complete and runtime-proven. Collection-level new-learning `PlannerService.plan()` remains unimplemented. |
| User practices | IMPLEMENTED | Flutter executes MCQ, CLOZE, DICTATION, TRANSLATION, and SENTENCE_BUILD through one `ReviewBloc`; 5L-3 proved all five on Android. |
| Assess real performance | IMPLEMENTED WITH DEBT | Exact deterministic assessment and strict semantic assessment are operational. Deterministic text matching is intentionally binary; live partial/uncertain UI branches were not exercised. |
| Update mastery | IMPLEMENTED WITH DEBT | Atomic authoritative path updates score, confidence, samples, and version. Sense collapse can aggregate mastery incorrectly. |
| Update skill state | IMPLEMENTED | Deterministic mapping and atomic versioned aggregation are implemented; 5L-3 proved grammar/listening/reading/vocabulary mutation. |
| Update review / FSRS | IMPLEMENTED | FSRS 6.3.1 is isolated behind `FSRSAdapter`; binary accepted outcomes update ReviewState and append ReviewEvent atomically. |
| Find knowledge gaps | IMPLEMENTED WITH DEBT | Mastery gap, skill gap, and overdue signals drive review; content relevance supports new learning. Review scoring intentionally lacks content factors until a trusted LearningObject is resolved. |
| Generate next session | IMPLEMENTED WITH DEBT | Due-review generation, start/resume, lazy materialization, next, completion, and empty queue are runtime-proven. General new-learning session generation remains partial. |
| Repeat | IMPLEMENTED | 5L-3 completed five primary items, two naturally re-due follow-ups, three completed sessions, and a final empty queue without duplicate state mutation. |

## D. Final system architecture

The working V1 path is:

```text
Supabase Auth JWT
  -> CurrentUser
  -> LanguageProfile / learner-owned repositories
  -> ReviewState candidates
  -> eligibility + deterministic scoring + selection
  -> ReviewContext + ReviewActivityPlan
  -> reserved/lazy materialization
  -> learner-safe ActivityExecution DTO
  -> Attempt
  -> deterministic or semantic Assessment
  -> policy-approved Evidence
  -> v3.apply_assessment_application
       -> ConceptMastery
       -> LearnerSkillState
       -> ReviewState via FSRSAdapter target
       -> ReviewEvent
       -> AssessmentApplication
  -> next review opportunity
```

Content preparation is a separate upstream path:

```text
Video -> Transcript -> TranscriptSegment
      -> bounded grounded candidates
      -> DictionaryEntry / Concept / LearningObject
      -> contextual enrichment
```

`LLMProvider` is a replaceable structured-generation boundary. The LLM proposes content or returns semantic judgments; it never receives authority to identify the learner or mutate learner state.

## E. Domain invariants

### Separation status

| Separation | Status | Finding |
|---|---|---|
| DictionaryEntry != Concept != LearningObject | Boundary modeled; identity defect present | Separate models, tables, repositories, and links exist. The Concept resolver nevertheless keys identity by normalized form rather than sense. |
| ConceptMastery != LearnerSkillState != ReviewState | Preserved | Concept-specific multidimensional learning, language-wide skills, and per-mode FSRS scheduling are separate. |
| ReviewMode != ActivityType | Preserved | Explicit mapper controls the supported relationship; `shadowing_prompt` remains unsupported. |
| Attempt != Assessment != Evidence | Preserved | Raw response, authoritative evaluation, and policy-approved learning signal remain distinct. Evidence is traceable in assessment feedback/application input rather than treated as the Attempt itself. |

Future work must preserve:

1. Server owns learner identity and state authority.
2. Concept is semantic/sense identity, never merely a surface string.
3. LearningObject is one occurrence in trusted content.
4. Mastery, broad Skill, and ReviewState are independent projections.
5. ReviewMode and ActivityType are mapped, not aliased.
6. Attempt, Assessment, and Evidence have distinct meanings and lifecycles.
7. FSRS calculations occur only through `FSRSAdapter`.
8. LLM output never directly owns learner state.
9. The client never receives hidden grading authority.
10. Semantic uncertainty or low confidence creates no Evidence.
11. Explicit review provenance is authoritative for review-origin activities.
12. Assessment application is idempotent at stable database identities.

## F. Content pipeline status

| Stage | Implemented | Automated | Runtime-proven | Finding |
|---|---:|---:|---:|---|
| Video/provider metadata | Yes | Yes | Not in 5L-3 | Real provider abstraction and persistence exist. |
| Transcript acquisition | Yes | Yes | Not in 5L-3 | Source track is persisted before downstream extraction. |
| Segment normalization | Yes | Yes | Not in 5L-3 | Invalid timing/text fails; ordering and sequence numbers are normalized. |
| Translation tracks | Yes | Yes | Not in 5L-3 | Mapping by sequence number may have partial coverage when provider segmentation differs. |
| Romanization | Yes | Yes | Not in 5L-3 | Provider/system-gated persistence is implemented. |
| Candidate extraction | Yes | Yes | Provider contract proven separately; not full ingestion runtime | Structured, bounded, grounded, deduplicated, and fail-closed. |
| Context verification | Yes, limited | Yes | Not full pipeline | Surface form must occur in source. Duplicate textual occurrences are not disambiguated by provider offsets. |
| Concept resolution | Yes, defective for polysemy | Yes | Basic resolution only | Same normalized form/type/language collapses senses. |
| LearningObject creation | Yes | Yes | Seeded objects used in 5L-3 | Occurrence index preserves repeated occurrences for one Concept. |
| Enrichment | Yes | Yes | Provider contract only | Contextual meaning, explanation, difficulty, value, and AI confidence persist as content data/diagnostics. |
| Learner relevance | Yes | Yes | Indirectly through planning tests | Computed separately from content-owned learning value. |

LLM extraction safeguards are intact:

- canonical Pydantic structured response;
- configured maximum candidate count;
- server-owned `source_segment_id`;
- normalized source-substring grounding;
- deterministic `(normalized_form, candidate_type)` deduplication;
- bounded retries and a typed, empty fail-closed result.

Remaining weak points are source-substring rather than exact occurrence-span verification, AI-proposed normalized form/type/rationale, provider availability/quality, and the Concept sense-key defect.

## G. Knowledge model status

`LearningObject` identity is correctly occurrence-specific: `(concept_id, transcript_segment_id, occurrence_index)` is unique, `occurrence_index > 0`, and repository upsert/read operations use all three fields. Tests prove repeated occurrences become indexes 1 and 2. The video-to-segment ownership invariant is still enforced in service logic rather than a composite database constraint.

`Concept` identity is **not yet safely sense-specific**. `ConceptResolver` calls `get_by_normalized()` and `upsert_by_normalized()`, while `v3.concepts` enforces:

```text
UNIQUE(language_code, type, normalized_text)
```

Consequences:

- financial *bank* and river *bank* of the same `ConceptType` cannot coexist;
- ConceptMastery and ReviewState can aggregate distinct senses;
- tests that manually assign two UUIDs to same-normalized Concepts prove downstream rubric isolation, but model a state the production schema rejects;
- LearningObject context protects semantic grading only after a distinct Concept identity exists.

Required correction: introduce a stable sense discriminator/identity policy and migrate resolver/repository/schema/tests without merging DictionaryEntry, surface form, and Concept. The exact representation belongs in a focused hardening round.

## H. Learner model status

The primary language profile is server-owned and contains `learning_language`, `support_language`, and completion state. The Android onboarding fix now initializes the authenticated learner/profile before updating the profile. Requests do not supply authoritative `user_id`.

Current ConceptMastery fields are recognition, comprehension, listening, recall, production, speaking, overall, confidence, sample_count, and version. `MasteryDimension` also declares pronunciation, but ConceptMastery and migration 018 have no pronunciation field, and `MASTERY_SCORE_DIMENSIONS` excludes it.

| Dimension | Status | Current evidence |
|---|---|---|
| recognition | ACTIVE | MCQ; real 5L-3 mutation |
| comprehension | ACTIVE | TRANSLATION; real 5L-3 mutation |
| listening | ACTIVE | DICTATION; real 5L-3 mutation |
| recall | ACTIVE | CLOZE; real 5L-3 mutation |
| production | ACTIVE | SENTENCE_BUILD; real 5L-3 mutation |
| speaking | NOT ACTIVE | Field exists; no enabled evidence-producing activity/evaluator |
| pronunciation | NOT ACTIVE | Enum/Skill exist; no ConceptMastery field or active evaluator |

The non-speech learner model is coherent. Speaking/pronunciation evolution is explicitly a Speech-phase contract change.

## I. Planner status

### New-learning planner

`Context -> Candidate Generation -> Eligibility -> Scoring -> Diversity -> Sequencing -> Session Assembly` exists and is tested for one explicitly supplied LearningObject. Candidate generation currently covers WATCH, NOTICE, MCQ, CLOZE, and DICTATION. The general collection-level `PlannerService.plan()` deliberately raises `PlannerNotImplementedError`. The REST assembly path is not transactionally atomic and uses compensating deletion; it has no session idempotency key.

Status: **PARTIAL**.

### Review planner

ReviewState candidate generation, eligibility, scoring, deterministic selection, context resolution, mapping, reservation, materialization, and session orchestration are complete. Selection is score-descending with deterministic tie-breaks and at most one candidate per Concept.

Status: **IMPLEMENTED WITH DEBT and production-proven in development**.

New-learning relevance weights are mastery gap 0.40, skill gap 0.25, learning value 0.20, and difficulty fit 0.15. Missing factors are omitted and remaining configured weights renormalized. Candidate scoring adds learner relevance and goal/activity fit under its own policy.

Review scoring uses mastery gap, skill gap, and overdue signal. Relevance, learning value, and difficulty fit are intentionally unavailable before ReviewContext resolves a trusted LearningObject; unavailable weights are omitted and available weights renormalized.

## J. Review architecture status

The executable matrix is:

```text
concept_to_meaning -> MCQ
meaning_to_concept -> CLOZE
audio_to_text      -> DICTATION
text_to_meaning    -> TRANSLATION
production_prompt  -> SENTENCE_BUILD
shadowing_prompt   -> unsupported
```

All five executable modes are automated and were proven in a real Android session backed by hosted development Supabase. Review sessions support queue preview, start/resume, current state, lazy/hybrid materialization, next, completion, and nothing-due. Explicit provenance travels with the activity: `review_origin`, `review_mode`, `review_state_id`, `source_review_state_version`, and `review_provenance_version`. Review-origin activities fail closed on missing or inconsistent explicit provenance rather than silently inferring a mode.

## K. Activity matrix

| ActivityType | MasteryDimension | Broad skill contribution | ReviewMode | Assessment |
|---|---|---|---|---|
| MCQ | recognition | vocabulary + reading | concept_to_meaning | deterministic selected-option equality |
| CLOZE | recall | vocabulary, or grammar for grammar Concepts | meaning_to_concept | deterministic normalized exact text |
| DICTATION | listening | listening | audio_to_text | deterministic normalized exact text |
| TRANSLATION | comprehension | reading | text_to_meaning | structured semantic assessment |
| SENTENCE_BUILD | production | grammar (intentional current mapping) | production_prompt | structured semantic assessment |
| WATCH | none | none | none | exposure-only/no evidence |
| NOTICE | none | none | none | no trustworthy evaluator/no evidence |

SPEAKING, SHADOWING, ROLEPLAY, and `shadowing_prompt` are not executable evidence paths in V1.

## L. Evidence matrix

Deterministic MCQ, CLOZE, and DICTATION are binary. Text normalization is NFKC, trim, casefold, and whitespace collapse; punctuation is intentionally preserved. MCQ compares the selected option index exactly.

Semantic TRANSLATION and SENTENCE_BUILD use the canonical verdict enum `correct | partially_correct | incorrect | uncertain`, bounded score/confidence, and a confidence threshold of `>= 0.7`:

| Outcome | Evidence | Mastery/skill | FSRS |
|---|---|---|---|
| binary correct/incorrect, confidence >= 0.7 | yes | yes | GOOD/AGAIN transition |
| partial, confidence >= 0.7 | yes | yes | no transition; binary grade calibration intentionally absent |
| confidence < 0.7 | no | no | no transition |
| uncertain | no | no | no transition |
| invalid/leaking/provider failure | no new assessment application | no | no transition |

## M. Skill mapping

| Evidence dimension | Context | Skill contribution |
|---|---|---|
| recognition | text activities | vocabulary + reading |
| comprehension | DICTATION | listening |
| comprehension | other text activities | reading |
| listening | any | listening |
| recall | grammar Concept | grammar |
| recall | other Concept | vocabulary |
| production | oral activity | speaking |
| production | grammar Concept or SENTENCE_BUILD | grammar |
| speaking | any | speaking |
| pronunciation | any | pronunciation |

The last two mappings are dormant because no corresponding trusted V1 evidence path exists. SENTENCE_BUILD-to-grammar is imperfect but deliberate and must not be silently redesigned during freeze hardening.

## N. Semantic assessment status

`TRANSLATION` and `SENTENCE_BUILD` share `SemanticAssessmentService` and a strict `LLMSemanticAssessment` model with `extra="forbid"`, 0..1 finite score/confidence bounds, and the existing verdict enum. Trusted target data is reconstructed server-side from persisted activity, Concept, LearningObject, transcript segment, transcript, session, and language profile.

Safety controls include:

- structured-output parsing rather than prose scraping;
- system/user prompt separation and explicit learner-response data delimiters;
- server validation of target IDs, language, canonical expression, occurrence text, and prompt projection;
- forbidden authority-key recursion;
- hidden-answer/reference/context leakage scanning;
- bounded response length at Attempt submission;
- low-confidence and uncertain no-evidence behavior;
- learner-safe feedback that omits provider, model, prompt, confidence, rubric, reference answer, and FSRS internals.

Focused and full tests cover correct, incorrect, partial, uncertain, confidence boundaries, malformed output, prompt injection, and leakage. 5L-3 live-proved negative TRANSLATION and positive SENTENCE_BUILD. Live partial/uncertain branches remain unproven on device.

## O. Provider architecture/status

```text
SemanticAssessmentService -> LLMProvider -> OpenAICompatibleLLMProvider
```

The OpenAI-compatible adapter uses SDK JSON-schema parsing, Pydantic validation, disabled SDK retries, and a bounded timeout. The semantic service owns bounded retries. Configuration selects base URL, API key, model, provider mode, structured-output mode, and timeout; activities cannot override them.

Environment policy:

- development: OpenCode Go allowed;
- test: fake provider allowed;
- staging/production: OpenCode Go and fake provider forbidden;
- release environments require an explicitly configured, production-eligible provider.

Architecture risk is low-to-moderate: the provider boundary is clean and fail-closed. Operations/product risk remains material: production provider selection and funded quota are unresolved, Gemini has historical 429/quota failures, OpenCode is development-only, semantic feedback took about 30–40 seconds in 5L-3, and MCQ generation sometimes required retries after strict validation failures.

## P. FSRS status

`fsrs==6.3.1` is pinned. `FSRSAdapter` maps ReviewState to/from `fsrs.Card`, uses `fsrs.Scheduler(enable_fuzzing=False)`, and is the only scheduling-math boundary. DeepLingo does not implement custom stability/difficulty formulas.

ReviewState identity is `(user_id, concept_id, review_mode)` and persists state, reps, lapses, stability, difficulty, last_reviewed_at, due_at, elapsed/scheduled days, and version. Transitions increment version and append a ReviewEvent with previous/resulting scheduling snapshots and explicit provenance.

## Q. Atomicity/idempotency status

`v3.apply_assessment_application(jsonb)` applies authoritative targets in one database transaction. It checks Assessment/Attempt/user identity and optimistic expected versions, then commits ConceptMastery, LearnerSkillState rows, ReviewState, ReviewEvent, and AssessmentApplication. Unique constraints establish:

- one authoritative Assessment per Attempt;
- at most one ReviewEvent per Assessment;
- one AssessmentApplication per Assessment.

The 5L-3 hosted smoke produced seven Attempts, seven Assessments, seven AssessmentApplications, and seven assessment-linked ReviewEvents after natural re-due work, without duplicate mutation.

Remaining ambiguity:

- Attempt creation itself has no client idempotency key. If the response is lost after insert, a retry can create a new attempt number; concurrent numbering can collide on the unique constraint.
- Two semantic assessment requests can both pay latency/cost before Assessment uniqueness chooses one authoritative result. State mutation remains protected, but inference is not single-flight.
- Activity payload materialization outside the review reservation RPC retains earlier read/compare/update race debt; the production review path has durable reservation identity.

These are P2 reliability/cost issues, not evidence of duplicate learner-state application.

## R. Auth/authority status

Supabase JWT verification yields `CurrentUser`; V3 learner-owned routes use `CurrentUser.id` for repository scope. Compatibility `user_id` query parameters are checked for equality and never drive identity. Content mutation requires a trusted content-ingestor role.

Legacy V1 library, vocabulary, dictionary personalization, and some video paths still accept caller-supplied `user_id` and are included by `app.main`. They do not define the V3 adaptive-core authority model, but they are unacceptable as a public production boundary and must be migrated, authenticated, or retired before launch.

## S. Supabase security status

**READY WITH DEBT** for continued architecture development.

5L-1 verified on hosted development Supabase:

- RLS enabled on all application tables in exposed `public` and `v3` schemas;
- public content read and learner own-row read policies are explicit;
- direct authenticated writes to mastery, skills, sessions, attempts, assessments, review state/events/materializations, and language profile are denied;
- critical RPC execute is revoked from PUBLIC/anon/authenticated and granted to service role;
- critical V3 RPCs are `SECURITY INVOKER` with fixed `v3, extensions` search paths;
- legacy views use security-invoker behavior;
- application-owned legacy functions have fixed search paths and least-privilege execution;
- cross-user isolation and direct-authority denial passed with two real Auth users;
- all 28 previously uncovered foreign keys received indexes; post-audit count was zero.

Remaining Supabase debt: leaked-password protection is disabled, `pg_trgm` remains in `public`, `public.mv_video_stats` is intentionally exposed read-only, and production migration baselining is incomplete.

Migration history is explicit: 030+ and the timestamped repair/hardening migrations are tracked; 001–029 are effectively present in hosted development but absent from its migration ledger. Blind replay would be unsafe. This is a production deployment/provenance blocker, not evidence of current effective-schema drift.

## T. Flutter architecture status

Flutter V2 is feature-first. Auth, onboarding, home, and review separate data, domain, application, and presentation responsibilities. `ReviewBloc` is the sole review-session UI owner and holds the pending Assessment retry Attempt ID.

Typed execution models exist for MCQ, CLOZE, DICTATION, TRANSLATION, SENTENCE_BUILD, and Unknown. Decoders accept learner-visible execution fields only. Renderers receive no expected-response payload, semantic rubric, score authority, Concept override, ReviewMode override, provider identity, or model selection. Unknown/malformed activities fail to a safe unsupported state.

No frontend business-authority leakage was found. Flutter decides presentation and submits learner responses; the server decides identity, activity grounding, assessment, evidence, mastery, skills, and scheduling.

## U. Android/runtime proof status

5L-3 proved on a real Android emulator with the production Flutter V2 UI, real Supabase Auth, hosted development Supabase, FastAPI, and OpenCode Go:

- sign-in and persisted session restore;
- onboarding with English learning language and Vietnamese support language;
- Home navigation and Review entry;
- a mixed MCQ/CLOZE/DICTATION/TRANSLATION/SENTENCE_BUILD session;
- correct and incorrect feedback;
- trusted audio seek/replay/progress and background/foreground continuity;
- positive written production and negative semantic comprehension;
- completion, naturally re-due follow-ups, and empty queue;
- persisted mastery, skills, FSRS state, events, applications, and clean fixture teardown.

Device/runtime debt: exact audible/sample-level DICTATION boundaries need human certification; dark theme was not exercised; post-Attempt injected provider failure and live partial/uncertain UI branches were automated-only; development semantic latency was poor; and strict MCQ validation exposed provider variability.

## V. System capability matrix

| Capability | Backend | Database | Flutter | Automated tests | Real runtime proof | Status | Debt |
|---|---|---|---|---|---|---|---|
| Content ingestion | yes | yes | n/a | yes | no full pipeline | IMPLEMENTED WITH DEBT | provider/track variability |
| Candidate extraction | yes | result only | n/a | yes | provider contract only | IMPLEMENTED WITH DEBT | occurrence span and provider quality |
| Knowledge resolution | yes | yes | n/a | yes | seeded graph used | PARTIAL | same-form senses collapse |
| Enrichment/relevance | yes | yes | n/a | yes | no end-to-end ingestion proof | IMPLEMENTED WITH DEBT | provider quality; incomplete factors |
| Language profile | yes | yes | yes | yes | yes | IMPLEMENTED | onboarding ordering fixed in 5L-3 |
| Mastery/skills | yes | yes | read/feedback only | yes | five dimensions/four skills | IMPLEMENTED WITH DEBT | sense identity; speech dormant |
| New-learning planner | single LO | session/activity tables | no product loop | yes | no | PARTIAL | general `plan()` absent |
| Review planner | yes | yes | yes | yes | yes | IMPLEMENTED | missing content factors by design |
| Activity generation/validation | yes | yes | typed rendering | yes | five review modes | IMPLEMENTED WITH DEBT | MCQ variability/latency |
| Deterministic assessment | yes | yes | feedback | yes | yes | IMPLEMENTED | exact-match strictness intentional |
| Semantic assessment | yes | yes | safe feedback | yes | positive + negative | IMPLEMENTED WITH DEBT | latency/provider gate |
| Atomic application | yes | RPC | consumes result | yes | yes | IMPLEMENTED | inference not single-flight |
| FSRS review | adapter | state/events | orchestration UI | yes | yes | IMPLEMENTED | short intervals during long sessions |
| Auth/security | JWT | RLS/grants | Supabase session | yes | yes | IMPLEMENTED WITH DEBT | legacy routes/release controls |

## W. Learning evidence matrix

| Learning dimension | Activity | Assessment | Evidence | Broad skill | ReviewMode | Runtime proven? |
|---|---|---|---|---|---|---:|
| recognition | MCQ | exact option | binary recognition | vocabulary + reading | concept_to_meaning | yes |
| recall | CLOZE | normalized exact text | binary recall | vocabulary or grammar | meaning_to_concept | yes |
| listening | DICTATION | normalized exact text | binary listening | listening | audio_to_text | yes |
| comprehension | TRANSLATION | semantic structured | continuous comprehension when accepted | reading | text_to_meaning | yes |
| production | SENTENCE_BUILD | semantic structured | continuous production when accepted | grammar | production_prompt | yes |
| speaking | none | none | none | speaking dormant | none | no |
| pronunciation | none | none | none | pronunciation dormant | none | no |

## X. Security/authority matrix

| Authority | Client can submit? | Server derives/validates? | DB protects? | Learner-visible? |
|---|---:|---:|---:|---:|
| user identity | bearer token only | yes, verified JWT -> CurrentUser | RLS/FKs | own session identity only |
| Concept | no override | yes, persisted activity/context | FKs/server-only writes | display projection only |
| ActivityType | no | yes | persisted activity/check enums | yes |
| ReviewMode | no | yes, explicit provenance | enum/check/provenance constraints | not required by UI |
| expected answer/rubric | no | yes | server-only persistence | no |
| score/verdict | no | assessor + policy | server-only write/check bounds | learner-safe result |
| Evidence | no | policy | atomic service/RPC path | no raw authority payload |
| ConceptMastery | no | atomic updater | RLS/grants/version check | not in execution DTO |
| broad Skill | no | deterministic mapper | RLS/grants/version check | not in execution DTO |
| FSRS rating/state | no | ReviewUpdatePolicy + FSRSAdapter | RLS/grants/version check | no internals |
| provider/model | no | deployment config | server secret/config boundary | no |

Legacy V1 caller-ID endpoints are the documented exception outside the V3 learner path.

## Y. Product/runtime matrix

| Flow | Automated | Android runtime | Real Supabase | Real provider |
|---|---:|---:|---:|---:|
| Auth | yes | yes | yes | n/a |
| Onboarding | yes | yes | yes | n/a |
| MCQ | yes | yes | yes | yes for generation |
| CLOZE | yes | yes | yes | yes for generation |
| DICTATION | yes | yes | yes | no semantic call needed |
| TRANSLATION | yes | yes | yes | yes, negative branch |
| SENTENCE_BUILD | yes | yes | yes | yes, positive branch |
| Completion | yes | yes | yes | n/a |
| Empty queue | yes | yes | yes | n/a |

## Z. Frozen V1 interfaces

| Interface | Classification | Note |
|---|---|---|
| `CurrentUser` authentication boundary | FROZEN | Learner identity always comes from verified auth. |
| LanguageProfile API/model | FROZEN | Primary/support language and completion semantics are established. |
| ActivityExecution DTO family for five modes + Unknown | FROZEN | Learner-safe typed projection; additive future activity types must not expose authority. |
| Attempt response envelope and assessment endpoint shape | STABLE WITH DEBT | Additive idempotency may evolve creation input. |
| Learner-safe Assessment feedback DTO | FROZEN | Correct/incorrect/partial/uncertain semantics are established. |
| Review queue/session/start/state/next APIs | FROZEN | Hybrid lazy orchestration is product-proven. |
| ReviewState identity `(user, Concept, ReviewMode)` | STABLE WITH DEBT | Stable after Concept sense identity is fixed. |
| `LLMProvider` | FROZEN | Production implementation remains selectable. |
| canonical `LLMSemanticAssessment` schema | FROZEN | Do not weaken strictness or authority exclusions. |
| `v3.apply_assessment_application` atomic boundary | FROZEN | Payload may only evolve compatibly and with migration/tests. |
| Concept persisted identity | NOT FROZEN | Must become sense-aware. |

## AA. Expected-to-evolve interfaces

Speech phase is expected to evolve:

- microphone permission/capture UI;
- recording format and local lifecycle;
- audio upload/storage identity, retry, and idempotency;
- retention/deletion/privacy controls;
- STT and pronunciation provider adapters;
- alignment/timing artifacts;
- speaking versus pronunciation Evidence policy;
- ConceptMastery support for pronunciation, if Concept-level pronunciation mastery is retained;
- speaking/pronunciation broad-skill aggregation;
- SHADOWING execution and assessment contracts.

These are not predesigned or enabled by this audit.

## AB. Production blockers

There are no P0 data-corruption or active cross-user-access findings in the audited V3 core. Public production launch is nevertheless blocked by:

1. production semantic provider selection, quota, live contract gates, latency budget, and operations plan;
2. clean production migration baseline, especially effective but untracked 001–029 history;
3. migration/authentication or retirement of legacy routes accepting caller-supplied user IDs;
4. Supabase leaked-password protection and password-reset deep-link completion;
5. Concept sense identity before trusting learner histories across diverse public content.

## AC. Technical debt register

### P0 — production blocker requiring immediate containment

None found in the current guarded development architecture. A P0 would mean active cross-user access, credential exposure, or known duplicate/corrupt authoritative mutation; current tests and hosted smoke do not show one.

### P1 — should resolve before public rollout or before noted phase gate

| Debt | Impact | Gate |
|---|---|---|
| Concept identity collapses same-form same-type senses | Wrong mastery/review aggregation; violates semantic identity invariant | before V1 freeze and Speech |
| No production semantic provider selected/proven | Semantic activities cannot be released safely/reliably | before staging/public production |
| Legacy routes accept caller `user_id` | Authority bypass risk if exposed as learner APIs | before public production |
| Hosted 001–029 migration history incomplete | Unsafe/reproducibility risk for clean production deploy | before production environment |
| Leaked-password protection disabled | Weaker account security | before public production |
| Password reset lacks app deep-link/reset-complete flow | Recovery email cannot complete a polished mobile recovery journey | before public production |

### P2 — important hardening

| Debt | Impact |
|---|---|
| Semantic latency around 30–40 seconds in development | Poor interactive UX/timeouts |
| AI MCQ generation variability | Strict validation causes pauses/retries |
| Exact DICTATION boundary not human-certified | Potential clipped/extra audible material |
| Live post-Attempt failure injection absent | Retry behavior automated, not device-proven |
| Live partial/uncertain UI branches absent | Safe UI automated, not provider/device-proven |
| Semantic inference race | Duplicate provider cost/latency before one Assessment wins |
| Attempt creation timeout ambiguity | Retry may create a second numbered Attempt |
| Short FSRS intervals during long semantic sessions | Items can become due before a long session finishes |
| Activity persistence/new-learning session assembly race/atomicity debt | Concurrent non-review materialization can race; compensating cleanup only |
| `pg_trgm` in public schema | Advisor/security hygiene debt requiring tested relocation |
| Public `mv_video_stats` exposure | Safe only while fields remain public aggregate content |

### P3 — deferred optimization/maintenance

| Debt | Impact |
|---|---|
| Pydantic class-Config deprecations | Future Pydantic 3 migration work |
| FastAPI `on_event` deprecation | Future lifespan migration |
| deprecated `gotrue` package warning | Dependency modernization |
| pytest-asyncio default loop-scope warning | Future test behavior could change |
| unused-index notices | Observe real workload before removal |
| content ingestion real-runtime coverage | Confidence/observability gap, not current product-loop breakage |
| translated-caption sequence alignment | May yield partial translation coverage |
| device dark-theme coverage | UI quality gap |

## AD. Must fix before Speech

1. Make Concept identity sense-aware through resolver, repository, schema, and real persistence tests.
2. Re-run the five-mode review regression after migration to prove existing mastery/ReviewState identity and semantic targets remain coherent.

Speech infrastructure reconnaissance may discuss provider/storage choices in parallel conceptually, but production implementation should not add speaking/pronunciation Evidence onto an identity known to merge senses.

## AE. Must fix before public production

- all P1 items in section AC;
- demonstrate a production-eligible provider with positive, negative, and prompt-injection live gates;
- define acceptable semantic/materialization latency and failure UX;
- authenticate/retire legacy caller-ID routes;
- establish reproducible production migrations and backup/rollback procedures;
- enable leaked-password protection and finish mobile password-reset deep linking;
- certify DICTATION audible boundaries on representative devices/content;
- confirm the intentional public materialized-view projection remains non-sensitive.

## AF. Safe to defer

- full collection-level new-learning planning, provided V1 is explicitly review-centric and no UI claims otherwise;
- `pg_trgm` relocation until a dedicated dependency-tested migration;
- unused-index tuning until workload evidence exists;
- deprecation cleanup that is not on an imminent breaking upgrade path;
- dark-theme expansion and broader device matrix;
- semantic partial-to-FSRS calibration (partial must continue to produce no FSRS transition);
- SHADOWING, SPEAKING, PRONUNCIATION assessment, and ROLEPLAY until their foundation gates are complete.

## AG. Adaptive Learning Core V1 scope

V1 includes:

- real-content-backed transcript segments and LearningObjects;
- semantic Concepts, subject to the required sense-identity fix;
- primary/support language profile;
- multidimensional ConceptMastery and broad language Skill state;
- deterministic learner relevance and review selection;
- five-mode mobile review sessions;
- recognition via MCQ;
- recall via CLOZE;
- listening transcription via DICTATION;
- semantic comprehension via TRANSLATION;
- written production via SENTENCE_BUILD;
- strict deterministic and semantic assessment;
- Evidence-gated atomic learner-state application;
- FSRS review scheduling and repeat loop;
- JWT authority, RLS/grants, and learner-safe execution/feedback DTOs.

General autonomous new-learning planning is only partial and must not be presented as complete V1 capability.

## AH. Explicitly excluded from V1

- speaking assessment;
- pronunciation assessment;
- SHADOWING execution/evidence;
- ROLEPLAY;
- learner audio recording/upload/storage;
- speech alignment and pronunciation scoring;
- a selected public-production semantic provider;
- broad public-production launch readiness.

## AI. Product capability statement

Today, an authenticated learner can choose learning/support languages and complete a server-authored mobile review session containing recognition, recall, listening transcription, semantic comprehension, and written-production tasks grounded in trusted content. The server safely assesses responses, applies accepted Evidence atomically to Concept mastery and broad skills, schedules the next review through FSRS, resumes interrupted sessions, and reaches completion or an empty due queue. This capability has been proven in a development Android/hosted-Supabase loop; it does not include speech or pronunciation assessment and should not yet be exposed as public production.

## AJ. Database changes

**NONE.** This audit created no migration. The follow-up Concept sense-identity correction is expected to require a forward migration; historical files must not be edited.

## AK. Flutter production changes

**NONE.** The audit did not change Flutter production code.

## AL. Backend regression

Focused audit slice:

```text
109 passed
```

It covered knowledge resolution, translation foundation/enablement, sentence-build foundation, review-session orchestration, transactional assessment application, Supabase security contracts, and provider environment policy.

Final full gates:

```text
python -m pytest
  940 passed, 6 opt-in live-provider tests skipped, 17 warnings
python -m compileall app test
  PASS
git diff --check -- app docs test supabase requirements.txt scripts
  PASS
python -m pip check
  No broken requirements found
```

Warnings are the registered P3 maintenance debt: Pydantic class-based Config,
deprecated `gotrue`, FastAPI `on_event`, and an unset future pytest-asyncio
fixture-loop default. No backend production file was changed by the audit.

## AM. Flutter regression

Final gates:

```text
flutter analyze
  PASS, no issues
flutter test
  101 passed
```

No APK rebuild was required because Flutter code did not change.

## AN. Architecture readiness

**SMALL FIX REQUIRED.** The adaptive review architecture is ready for the Speech phase after Concept identity becomes sense-aware and the regression remains green.

## AO. Public production readiness

**NOT READY.** This is independent of architecture-phase readiness. Provider operations, legacy authority routes, production migration baselining, account security/recovery, and product latency/device certification remain blockers.

## AP. Recommended next phase

Immediate gate:

```text
5L-4 — Concept Sense Identity Hardening
```

After that focused fix passes:

```text
5M-1 — Speech Infrastructure Reconnaissance
```

5M-1 must answer, without enabling SHADOWING yet:

- microphone capture and mobile permissions;
- recording format and duration bounds;
- upload/storage ownership, encryption, retention, deletion, and privacy;
- STT and pronunciation-provider capabilities;
- word/phoneme alignment and confidence semantics;
- separation of speaking versus pronunciation Evidence;
- provider cost, latency, quota, and regional/data-processing constraints;
- offline/interrupted upload retry and idempotency;
- learner-safe feedback and raw-audio access boundaries.

The non-speech architecture is close to freeze and strong enough to justify a narrow correction, not a redesign. Public launch remains a separate gate.
