# 6A-7B — Executable video-learning activity policy

## Failure classification and decision

The read-only, four-occurrence live reproduction used the explicit qualified
OpenRouter development model and naturally prepared content from the public
6A-6 video. The initial run and final-round recheck both returned 4/4 provider
HTTP 429 (`RateLimitError`) before structured parsing; 0 schema, payload,
blank-grounding, answer-mismatch, semantic, evidence-policy, or persistence
failures were observed in either bounded set. Earlier 6A-7 logs contain HTTP
200 followed by adapter-classed transport failures, but did not record the
underlying SDK exception class. Those historical failures cannot honestly be
assigned to parsing, prompting, or grounding from available evidence. The
development quota is an availability failure, not grounds to relax the
structured contract. The provider selection, schema, and no-fallback policy
are unchanged.

The old CLOZE prompt asked an LLM to choose a blank and reproduce an exact
source sentence. Validation then required the source to be unchanged except
for that blank and required one uniquely traceable target. This is a
structural mismatch in responsibility: 6A-4 already supplies the authoritative
code-point occurrence span, so blank selection need not be generative. It is
a risk found by contract audit, not a proven cause of the observed 429s.

Video first-learning CLOZE now replaces exactly the selected LearningObject
span in the trusted TranscriptSegment and keeps the exact occurrence text as
the hidden answer. It remains a contextual source-recall exercise; no new
ActivityType, rubric, or scoring normalization was introduced. The existing
mapping from CLOZE to `meaning_to_concept` is broader than the immediate
exercise cue (which is source context, not a pure meaning prompt). That
pedagogical naming debt does not cause generation failure and is not changed
in this round. Review-origin CLOZE still uses its existing AI generator and
validator path.

## Capability before assembly

The server filters candidate types for each trusted video occurrence before
planner eligibility/scoring/selection. Deterministic CLOZE requires paired
in-range code-point offsets, exact evidence-text equality, a nonempty lexical
target, remaining sentence context, and safe Unicode boundaries. The
replacement blanks only the selected occurrence even if the same text appears
elsewhere. DICTATION requires the existing trusted playable source-audio
context, not timing fields alone. Objects without an executable type are not
assembled. The planner still reuses its ordinary candidate, relevance,
eligibility, score, diversity, and sequence stages; capability is an
eligibility filter, not a score penalty.

The provider-neutral Product V1 video policy now allows CLOZE and DICTATION,
with the existing cap of three and same-activity limit of one. Thus a ready
video with both capabilities selects at most two activities (one of each) on
distinct Concepts; fewer are allowed when trustworthy source capability is
narrower. MCQ generation remains available elsewhere, but the video policy is
deliberately deterministic-only: MCQ's current executable generator requires
a bounded external AI call, and its availability/content-validity cannot be
established from the trusted LearningObject/context before session assembly.
That is the explicit pre-assembly capability rule, not a reaction to the
observed free-model 429s or a provider-specific branch. MCQ can be
reconsidered when video context has a provider-independent executable
contract. This is a server-owned policy, not a client option or post-commit
downgrade.
WATCH/NOTICE and semantic Review activities remain outside this entrypoint
for the reasons recorded in 6A-7.

Existing validation remains mandatory. The video-deterministic CLOZE branch
strengthens grounding by checking the selected LearningObject/Concept/segment
IDs, exact code-point offsets, exact source sentence, exact target text, and
the sole blank transformation. The old text-count validator would reject a
legitimate repeated occurrence even when the exact selected span is known;
the targeted branch fixes that validator mismatch without changing the
review/AI branch. The expected answer and internal span/Concept authority
stay in server-side payloads. The execution DTO exposes only `cloze_text`.
Assessment still applies NFKC, trim, casefold, whitespace collapse, and
punctuation-preserving exact comparison.

If materialization fails, `/next` returns a retryable fail-closed status for
the same SessionActivity. It neither marks the activity complete nor swaps
types after commit. A retry of an identical valid deterministic payload
reuses the persisted activity; a conflicting payload retains the existing
conflict behavior. ReviewState initialization and Review-origin behavior are
unchanged.

## Verification and handoff

Four naturally prepared occurrences spanning multi-token expressions,
inflection, punctuation-adjacent context, and a short expression passed
deterministic generation plus the existing structure, grounding, semantics,
and evidence-policy checks (4/4). Focused tests cover the exact repeated-source
case `I put it off, then put it off again.` (only occurrence #2 is blanked),
polysemy, emoji/code-point offsets, segment boundaries, malformed offsets,
hidden-answer execution, capability filtering, persistence retry, and the
unchanged Review AI dispatch/materialization/assessment path. No prompt or
response-schema change was made; video CLOZE is routed around AI while
review-origin CLOZE keeps its existing AI contract. Validation was not
weakened: the deterministic video branch requires exact trusted IDs, offsets,
source, target, and the sole span replacement.

The uncapped default runtime smoke used the previously auto-prepared video
with 10 usable LearningObjects, a disposable authenticated learner, the
normal FastAPI API, hosted development Supabase, and an externally reachable
Redis broker with a separate Celery worker. Two concurrent starts plus a
retry resolved to one session with two server-selected activities. CLOZE and
DICTATION both materialized, executed, and were assessed through the normal
Attempt/Assessment endpoints. The `/next` response reported completed and the
authoritative database row had `LearningSession.status=completed`. Two
ConceptMastery rows, six skill-state rows, two initial ReviewStates, and
ReviewEvents were observed. Replaying the first Assessment preserved exactly
one AssessmentApplication and one ReviewEvent, and left the full ReviewState,
Mastery, and Skill rows unchanged (FSRS version remained 1). A learned Concept
appeared in the authenticated review queue. No LearningObjects, Concepts, or
ReviewStates were seeded, and the disposable learner/session data was removed.
This smoke did not consume an OpenRouter generation request because the
selected types are deterministic; the qualified provider remains configured
for other capabilities.

No database migration, provider-policy change, or Flutter change was needed.
The backend default session is ready for 6A-8 general Learning Session UI.
Remaining product debt is the exact pedagogical interpretation of
`meaning_to_concept` for contextual CLOZE, plus future requalification before
MCQ is reintroduced to video first learning. Production provider selection
and Android UI proof remain separate gates.
