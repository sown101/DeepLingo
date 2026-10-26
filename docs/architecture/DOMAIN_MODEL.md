# Canonical domain model

Canonical business owners, entities and invariants. Code lives in `backend/app/modules/<owner>/`
(ADR-015); ownership is business authority, not a new database schema.

## Domain ownership matrix

| Owner | Entities / values | Policies / application responsibilities |
|---|---|---|
| identity | CurrentUser, verified principal, authorization capabilities | verification, own-resource primitives, trusted ingestor check |
| content | Language/reference catalog, Channel, Video, VideoTranscript, TranscriptSegment, SegmentTranslation, RomanizationSystem, SegmentRomanization, DictionaryEntry, Concept, ConceptDictionaryLink, LearningObject, Library association, prepared context | ingestion/normalization, trusted resolution, spans, enrichment, preparation/readiness, playback/Concept views |
| learning | LearningSession, SessionActivity, ActivityType (shared via `app/kernel`), PlannerContext/Candidate/Decision, GeneratedActivity, ValidatedActivity | relevance-assisted planning, eligibility/scoring/ordering, generation/validation/persistence/execution, Practice progression |
| assessment | Attempt, Assessment, Evidence, semantic verdict/decision, AssessmentApplication | raw submission, deterministic/semantic evaluation, acceptance policy, authoritative application coordination |
| learner | Profile, language preferences/profile, ConceptMastery, MasteryDimension, LearnerSkillState, SkillType, SkillContribution, relevance projection | learner initialization, validated preferences, mastery target calculation, evidence-to-skill mapping/aggregation |
| review | ReviewState, ReviewMode, ReviewGrade, ReviewEvent, ReviewCandidate/Context/ActivityPlan, materialization reservation, review-session policy/view | due selection, mapping/provenance, FSRS scheduling proposal, review start/resume/progression |

Review sessions reuse LearningSession/SessionActivity physical identities.
Learning owns their generic record lifecycle; Review owns review-specific goal,
reservation and scheduling policy. No duplicate review_sessions table is proposed.
AssessmentApplication coordinates effects; it does not own the business definitions
of ConceptMastery, LearnerSkillState or ReviewState.

## Knowledge is not one object

`DictionaryEntry != Concept != LearningObject`.

DictionaryEntry is language reference, meaning/lexical information independent of
a learner and independent of one video. Links can connect reference to Concepts.
Concept identifies a semantic sense. Current persisted uniqueness is
`(language_code, type, normalized_text, sense_key)`, not surface form alone.
A financial bank and river bank can retain different Concept IDs and histories.
Trusted resolver validates candidate sense identity before persistence;
provider-proposed sense strings are not unquestioned authoritative IDs.
Historical UUID-backed legacy sense keys are provenance debt, not proof of curated senses.

LearningObject is concrete Concept evidence in a trusted transcript segment/video.
Its durable ID and occurrence_index remain stable. Exact half-open Unicode codepoint
span `[start_codepoint, end_codepoint)` plus evidence_text ground the occurrence.
Current uniqueness includes Concept/segment/occurrence index and an exact-span index.
Repeated occurrences remain separate. Ambiguous historical null-span rows are not
promoted to trusted interactive occurrences.

The 6A-4 trigger verifies segment text, range, evidence and video linkage and prevents
moving grounded identity. Transcript text with LearningObjects is protected.
Frontend UTF-16 conversion is rendering only; it cannot redefine the span.
Source text is not interchangeable with translated or normalized display text.

Evidence:
[knowledge models](../../backend/app/modules/content/domain/knowledge.py),
[sense migration](../../backend/supabase/migrations/20260924023458_v5l4_concept_sense_identity.sql),
[span migration](../../backend/supabase/migrations/20260924030255_trusted_transcript_occurrence_spans_v6a4.sql).

## Three separate learner projections

`ConceptMastery != LearnerSkillState != ReviewState`.

ConceptMastery: one learner/Concept, multiple dimensions with overall, confidence,
sample count and version. Accepted learning Evidence drives it.
LearnerSkillState: one learner/language/skill, broad aggregation of skill contributions;
a low sample/confidence state must not be presented as a proven proficiency score.
ReviewState: one learner/Concept/ReviewMode, due date, FSRS fields and version.
A scheduler cannot replace mastery computation and a mastery score cannot choose
a new due date by itself. ReviewEvent records a traced scheduling transition.

Zero, missing, low-confidence and uncertain are distinct states, not interchangeable.
WATCH/NOTICE exposure does not fabricate strong assessed gains.
Language preferences are learner choices validated and persisted by the server;
the execution resolves its language from trusted session/content/preference context.

## Activity and review are different axes

`ReviewMode != ActivityType`.

ActivityType describes an executable interaction. ReviewMode describes the retrieval
direction/scheduling opportunity. Explicit server mapping chooses a compatible activity.
Concept-to-meaning, meaning-to-concept, audio-to-text, text-to-meaning and production
can share generic activity infrastructure without losing review provenance.
Enum members for speaking/shadowing/roleplay do not mean those modalities are enabled.
[ADR-014](adr/014-speaking-practice.md) enables shadowing and JAM only as non-evidential
practice feedback outside Attempt/Assessment/Evidence; speaking review/assessment stays disabled.
Audio context is trusted source-video timing, not learner-owned grading context.

Video Practice currently selects bounded unique Concepts/types from usable prepared
occurrences (current product policy CLOZE/DICTATION). Its generic RPC allows a broader
existing set; that is not permission to broaden the current selector.
General PlannerService.plan remains unimplemented; existing single/multi-object
ordering and bounded video planning do not imply unrestricted general planning.

## Input, judgment and learning signal

`Attempt != Assessment != Evidence`.

Attempt: raw learner interaction, durable ownership and activity linkage.
Clients submit a durable UUID-keyed raw response; the server allocates the history number
in the sole immutable writer RPC ([ADR-009](adr/009-immutable-attempt-submission.md)).
Client timing/metadata are observational, not grading authority.

Assessment: one authoritative evaluation per Attempt, persisted independently of
learner-state effects. Deterministic evaluation uses trusted expected response.
Semantic evaluation uses trusted context and canonical structured judgment.

Evidence: a policy-approved score/dimension/weight/confidence with provenance.
It is an in-process typed signal and traced assessment/application data, not a
separate evidence table today. Do not invent a table or event store in documentation.
Semantic uncertain/invalid/low-confidence results produce no learning Evidence.
The existing semantic confidence minimum remains 0.7.
An accepted incorrect result can be valid negative Evidence, not provider failure.

AssessmentApplication: unique assessment_id marker plus atomic persistence of
server-computed learner/review targets. Retry must finish an unapplied existing
Assessment, not assume existence means completion.

## Scheduling and model neutrality

FSRSAdapter alone translates ReviewState/ReviewGrade into FSRS library inputs and
back into a proposed ReviewState transition. No SQL/client/provider FSRS formulas.
It is review infrastructure behind the `SchedulingAlgorithm` port; nothing else imports the FSRS SDK.

LLMs return proposals or judgments constrained by canonical schema, grounding,
leakage validation and injection protection. They cannot mutate identity, mastery,
skills, scheduling, ownership or completion. Provider choice is infrastructure,
not a learning-policy decision.

## Content readiness

Video processing readiness (watchable persisted transcript) is separate from learning
preparation readiness. Preparation is global; enrichment is support-language-bound.
`ready` requires usable exact-span enriched occurrences for the prepared language;
it is not a promise of every explanation language.
Partial successes survive retry. `no_content` is not silently substituted for provider
failure; `failed` is a separate safe/retryable product state.

See [authoritative writes and transactions](DATA_AUTHORITY.md) for persistence details.

