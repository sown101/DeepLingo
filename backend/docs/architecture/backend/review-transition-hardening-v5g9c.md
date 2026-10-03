# Review Transition Hardening v5G-9C

Round 5G-9C hardens the existing assessment to review scheduling path. It does not add adaptive review selection, planner behavior, mobile behavior, Neo4j integration, LLM grading changes, or new grade calibration.

## Implemented

The authoritative idempotency invariant is:

`Attempt -> one authoritative Assessment -> at most one ReviewEvent`

The database contract now models that with:

- `v3.assessments.attempt_id` unique via `assessments_attempt_authoritative_unique`
- `v3.review_events.assessment_id` required
- `v3.review_events.assessment_id` unique via `review_events_assessment_authoritative_unique`

These changes live in migration `030_review_transition_hardening.sql` instead of rewriting the earlier assessment/review-event table migrations.

The deterministic and semantic assessment services now call `AssessmentRepository.insert_authoritative_for_attempt`. A normal first write returns `created=True`. If a database uniqueness conflict has already produced an assessment for the same `attempt_id`, the repository fetches and returns the existing row with `created=False`. The domain service then returns `status="reused"`, so mastery, skill, review state, and review event consequences are not applied again.

## Review Lifecycle

The trusted lifecycle remains:

`Attempt -> Assessment -> Evidence -> MasteryUpdater -> ConceptMastery -> SkillAggregator -> LearnerSkillState -> ReviewUpdatePolicy -> ReviewScheduler -> FSRSAdapter -> ReviewState + ReviewEvent`

The concepts remain separate:

- `Assessment` is an interpretation of an attempt.
- `Evidence` is a policy-approved learning signal.
- `ConceptMastery` is learner knowledge state.
- `LearnerSkillState` is skill state.
- `ReviewState` is scheduling state.
- `ReviewEvent` is append-only scheduling history.

No mastery scores are copied into FSRS fields, and ReviewState is not the source of truth for learner knowledge.

## FSRS Boundary

FSRS execution is isolated behind:

`ReviewScheduler -> FSRSAdapter -> fsrs==6.3.1`

`ReviewScheduler` operates on DeepLingo domain values: `ReviewState`, `ReviewGrade`, and `ReviewEvent`. The adapter owns direct imports of `fsrs.Scheduler`, `fsrs.Card`, `fsrs.Rating`, and `fsrs.State`.

DeepLingo still uses the official library for scheduling math. 5G-9C does not implement custom stability, difficulty, or interval formulas.

## ReviewState Ownership

The business mutation path is:

`ReviewScheduler -> ReviewStateRepository.update_scheduling_state`

Other domain services do not directly update ReviewState. `ReviewStateService` remains read/initialization focused and still does not perform FSRS transitions.

## ReviewEvent Ownership

The append path is:

`ReviewScheduler -> ReviewEventRepository.append`

`ReviewEventRepository` exposes list, get-by-assessment, and append methods only. It does not expose update or delete operations. A persisted ReviewEvent records:

- `assessment_id`
- `attempt_id`
- `review_state_id`
- `review_mode`
- FSRS rating
- previous scheduling snapshot
- resulting scheduling snapshot
- reviewed timestamp
- trusted provenance

Snapshots intentionally exclude attempt answers, prompts, model diagnostics, raw response payloads, and mastery fields.

## Transaction Limitation

The current Python service path uses Supabase/PostgREST-style sequential repository calls. These calls must not be described as a single atomic transaction.

The implemented hardening makes duplicate assessment/review application idempotent at the stable database identity layer, but the following partial failure remains possible without a database transaction/RPC:

`ReviewState UPDATE succeeds -> ReviewEvent INSERT fails`

The scheduler surfaces that as `ReviewSchedulingError`; it does not report success. A small future database RPC is the correct follow-up if DeepLingo needs a fully atomic `ReviewState` update plus `ReviewEvent` append. The RPC should verify ownership and assessment identity server-side and should not expose user-controlled FSRS state, ratings, due dates, stability, difficulty, reps, or lapses.

## RLS And Service Role

RLS policies exist for `v3.assessments`, `v3.review_states`, `v3.review_events`, `v3.concept_mastery`, and `v3.learner_skill_states`.

The backend commonly uses server-side Supabase/service-role access for trusted writes. RLS existence is therefore not the same as request-scoped authorization by RLS. The application still enforces ownership through `CurrentUser.id` and repository lookups such as attempt/session ownership checks.

## Grade Mapping Preserved

5G-9C does not expand review grade calibration.

- MCQ/CLOZE/DICTATION score `1` maps to `GOOD`
- MCQ/CLOZE/DICTATION score `0` maps to `AGAIN`
- accepted semantic binary score `1` maps to `GOOD`
- accepted semantic binary score `0` maps to `AGAIN`
- partial semantic scores remain `NO_UPDATE`
- WATCH and NOTICE remain exposure-only `NO_UPDATE`

`HARD` and `EASY` remain future calibrated outcomes.

## Verified Locally

Unit tests cover sequential duplicate assessment reuse, concurrent duplicate assessment simulation, scheduler idempotency by `assessment_id`, ReviewEvent append-only repository shape, FSRS adapter isolation, state/event snapshot consistency, WATCH/NOTICE no-update behavior, partial semantic no-update behavior, and client-authority field exclusion from review update inputs.

Schema and RLS checks are static in this local environment when the Supabase CLI or `psql` is unavailable.

## Technical Debt

- `TD-5G9C-01`: ReviewState update and ReviewEvent append are still not one database transaction from the Python repository layer.
- `TD-5G9C-02`: Live concurrent Postgres verification requires an isolated database harness; local tests currently simulate concurrency with in-memory fakes plus static uniqueness checks.
- `TD-5G9C-03`: A future RPC should atomically apply a review transition and return `created` or `reused` without exposing user-controlled scheduling fields.
- `TD-5G9C-04`: Existing docs from earlier rounds that mention missing assessment uniqueness should be read as superseded by this migration contract once applied.

## Non-Goals

This round does not implement adaptive review selection, due review planner candidates, review ranking, LLM judging changes, HARD/EASY heuristics, triggers, Redis locks, event buses, Neo4j nodes, mobile changes, legacy flashcard migration, or generated activity changes.
