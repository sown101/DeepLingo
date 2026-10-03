# Review Update Policy Foundation v5G-9B

Round 5G-9B defines and applies the trusted scheduling update boundary.

It connects validated learner outcomes to ReviewState/FSRS without making ReviewState a mastery model and without implementing adaptive review selection.

## ConceptMastery vs ReviewState

`ConceptMastery` answers how well the learner knows or can use a concept.

`ReviewState` answers when that concept should be reviewed in a specific scheduling context.

5G-9B does not derive FSRS stability, difficulty, or state from ConceptMastery. It also does not derive ConceptMastery from FSRS state. `MasteryUpdater` remains the only ConceptMastery mutation authority.

## Assessment vs ReviewGrade

Assessments evaluate an attempt.

Review grades drive scheduling.

The scheduling grades are:

- `again`
- `hard`
- `good`
- `easy`

They are not synonyms for correct, incorrect, partially correct, or uncertain. In 5G-9B only exact, already-validated binary outcomes are mapped:

- score `1.0` -> `good`
- score `0.0` -> `again`

No `hard` or `easy` mapping is implemented yet. Partial scores produce `NO_UPDATE`.

## ReviewUpdatePolicy

`ReviewUpdatePolicy` is pure domain logic.

It accepts:

- trusted current user id
- trusted SessionActivity
- trusted Attempt
- persisted Assessment when present
- accepted Evidence when present
- assessment status

It returns `ReviewUpdateDecision` with status:

- `update`
- `no_update`

The policy does not call Supabase, repositories, FSRS, LLMs, `MasteryUpdater`, or `SkillAggregator`. It does not persist ReviewState or ReviewEvent.

## Activity Eligibility

| Activity | 5G-9B scheduling behavior | Review mode | Grade mapping |
| --- | --- | --- | --- |
| WATCH | `NO_UPDATE` | none | exposure only |
| NOTICE | `NO_UPDATE` | none | exposure only |
| MCQ | `UPDATE` for created deterministic evidence | `concept_to_meaning` | `1 -> good`, `0 -> again` |
| CLOZE | `UPDATE` for created deterministic evidence | `meaning_to_concept` | `1 -> good`, `0 -> again` |
| DICTATION | `UPDATE` for created deterministic evidence | `audio_to_text` | `1 -> good`, `0 -> again` |
| RECALL | `UPDATE` only for accepted semantic binary evidence | `meaning_to_concept` | `1 -> good`, `0 -> again` |
| TRANSLATION | `UPDATE` only for accepted semantic binary evidence | `text_to_meaning` | `1 -> good`, `0 -> again` |
| SENTENCE_BUILD | `UPDATE` only for accepted semantic binary evidence | `production_prompt` | `1 -> good`, `0 -> again` |
| SPEAKING | `NO_UPDATE` | none | unsupported |
| SHADOWING | `NO_UPDATE` | none | unsupported |
| ROLEPLAY | `NO_UPDATE` | none | unsupported |
| REVIEW | `NO_UPDATE` | none | unsupported until review activity semantics are explicit |

Activities without created validated outcomes return `NO_UPDATE`.

Reused duplicate assessments return `NO_UPDATE`.

## Semantic Evidence Requirements

Semantic activities can update ReviewState only when:

- the assessment exists
- assessor type is `llm`
- semantic evidence policy status is `accepted`
- evidence exists
- the semantic verdict is not `uncertain`
- the accepted score is exactly `0` or `1`

Low-confidence semantic outcomes and uncertain outcomes never update FSRS.

Partial semantic scores such as `0.25`, `0.5`, and `0.75` remain `NO_UPDATE` because there is no calibrated product mapping to FSRS grades yet.

## Deterministic Assessment Requirements

Deterministic MCQ, CLOZE, and DICTATION may update scheduling only after a created assessment with accepted evidence.

The mapping is exact and binary. No arbitrary thresholds are introduced.

## ReviewScheduler

`ReviewScheduler` is the only business service that mutates ReviewState.

It receives an accepted `ReviewUpdateDecision`, loads the trusted current ReviewState, calls py-fsrs, persists the resulting ReviewState, and appends one ReviewEvent.

It does not calculate review grades. Grade calculation belongs to `ReviewUpdatePolicy`.

It does not update ConceptMastery or LearnerSkillState.

`MasteryEvidenceService` has an explicit scheduler integration point. The default API factory does not force this dependency yet because 5G-9B has not defined when every eligible concept is guaranteed to have an initialized ReviewState. Wiring it unconditionally would make otherwise-valid assessment/mastery flows fail for concepts without review rows.

## FSRS Adapter

The selected dependency remains:

```text
fsrs==6.3.1
```

The adapter maps:

```text
ReviewGrade
-> fsrs.Rating
-> fsrs.Scheduler.review_card(...)
-> fsrs.Card
-> v3.review_states
```

DeepLingo's `new` ReviewState is converted to a py-fsrs learning card with nullable stability/difficulty. The resulting py-fsrs card is then converted back to relational ReviewState fields.

No custom FSRS formulas are implemented.

## ReviewEvent

Every successful ReviewState transition appends one ReviewEvent.

ReviewEvent stores:

- review_state identity
- optional attempt id
- review mode
- FSRS rating value
- policy provenance
- previous scheduling snapshot
- resulting scheduling snapshot
- reviewed timestamp

It does not store learner responses, expected answers, prompts, LLM diagnostics, assessment feedback, or mastery data.

ReviewEvent is append-only. The 5G-9B repository exposes append/list behavior only.

## Duplicate Behavior

Existing assessment duplicate semantics are reused.

When an assessment is reused:

- mastery is not updated again
- skill state is not updated again
- ReviewUpdatePolicy returns `NO_UPDATE`
- ReviewScheduler is not called
- no second ReviewEvent is appended

Concurrent duplicate races are not solved in this round.

## Transactionality Limitation

Assessment persistence, mastery update, skill aggregation, ReviewState update, and ReviewEvent append are not currently one database transaction.

5G-9B does not fake Python rollback semantics. If review scheduling fails after assessment/mastery work, the service raises an explicit `MasteryPersistenceError` rather than reporting clean success.

A future RPC or stored procedure should own atomic assessment-to-mastery-to-review transitions if strict all-or-nothing semantics become required.

Review event append failure after ReviewState persistence is reported as an explicit scheduling error. It is not reported as clean success, but it is not rolled back in Python.

## Security Boundary

Clients cannot provide authoritative:

- user id
- concept id
- review state id
- review mode
- grade
- FSRS state
- stability
- difficulty
- due_at
- reps
- lapses
- review timestamp
- provenance

The grade is produced by server-side policy from trusted assessment/evidence context.

There is no arbitrary `POST /review-state` endpoint.

## Legacy Separation

The 5G-9B path does not read or write:

- `flashcards`
- `flashcard_reviews`
- `user_vocabulary_progress`

Legacy vocabulary FSRS code remains separate and is not the v3 review source of truth.

## Future Adaptive Review Policy

Future rounds may add:

- calibrated semantic partial-score to grade mapping
- explicit `hard` and `easy` criteria
- review activity semantics
- adaptive due review selection
- planner integration
- transaction-backed scheduling transitions
- default production wiring once ReviewState provisioning semantics are settled
- FSRS parameter tuning and monitoring

5G-9B does not implement adaptive review selection, planner ranking, personalized queues, FSRS optimization, speech review, pronunciation review, mobile UI, Neo4j projection, or analytics.
