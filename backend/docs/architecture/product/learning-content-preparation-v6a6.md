# 6A-6 — Learning content preparation gate

## Trigger and state ownership

Successful persisted transcript processing changes the existing video
`processing_status` to `transcript_ready`, then dispatches
`deeplingo.prepare_video_learning_content`. Playback readiness never waits for
extraction. Reimporting an older transcript-ready global video also dispatches
if `learning_status=not_started`. Dispatch failure marks only learning
preparation failed/retryable; the video remains watchable. The database-to-
broker boundary is not transactional. A crashed worker can leave `processing`
until operations intervene; an outbox/lease recovery is deferred.

Separate global `v3.videos` state is `not_started → processing → ready`,
`no_content`, or `failed`. `ready` requires at least one exact-span,
Concept-bound, enriched LearningObject. `no_content` means no suitable
candidates and no processing errors. Zero usable objects with provider,
grounding, or enrichment errors is `failed`; it is retryable through the
owner-scoped learning retry endpoint. `learning_object_count` is the count of
usable enriched objects, not the number of raw persisted candidates.
`learning_preparation_version` contains policy and prompt versions;
timestamps, a safe failure class, and retryability remain internal.

## Worker and existing services

The dedicated Celery task atomically claims a single Video using a
conditional database UPDATE. Duplicate delivery cannot claim a `ready` or
`processing` row. The worker coordinates existing
`V3CandidateExtractionService → V3CandidateResolutionService →
LearningObjectEnrichmentService`; it does not redefine those contracts.
Extraction operates on persisted original TranscriptSegments with bounded
segment and candidate counts. The production default prepares up to 20
segments and asks for at most two candidates per segment; these limits are
configurable. The smaller candidate bound was verified against the current
development provider after its eight-candidate structured response ended at
the provider's length limit. No schema, grounding, or sense validation was
relaxed.

Candidate validation assigns the persisted segment ID, rejects invented or
ambiguous occurrence evidence, and deduplicates mechanically. Existing
Concept resolution uses `(language, type, normalized text, sense_key)`;
LearningObject upsert reuses the exact occurrence span. A retry retains
existing valid objects, enriches them, and may find further candidates. The
worker accepts partial success: each usable enriched object survives even if
other candidates fail. Object and Concept identity remain global, never
learner-specific. Learner relevance remains a separate concern.
Transient provider errors recorded before a successful structured retry do
not suppress resolution; only a terminal `failed_closed` extraction does.

## Language and interaction readiness

Prepared meanings/explanations are support-language-specific, but Concept
and LearningObject identity are source-language/global. Enrichment now keeps
per-language entries in internal `raw_ai_diagnostics.enrichments`, preserving
legacy `enrichment` reads. The worker prepares one configured support language
(`AI_PREPARATION_SUPPORT_LANGUAGE`, currently `vi`); the learner-safe Library
DTO exposes that language alongside the global learning status/count. The
transcript endpoint consults the learner's authoritative preference for that
learning language and exposes only exact-span annotations with bound,
nonempty enrichment for that support language. Unsupported language contexts
show ordinary watchable transcript text, never a tappable object that is
known to return 409. Future language coverage requires explicit preparation;
global `ready` does not mean every support language is prepared.

The Library summary/detail adds only `learning_status`,
`learning_object_count`, and `learning_prepared_language_code`. It does not
expose provider, prompt, retries, raw errors, confidence, or sense keys.
There is no Practice UI or learner-controlled extraction input. The retry
endpoint takes only an authorized Library item ID.

## Development proof and deployment debt

On guarded development project `sqlcckgdfxyrepqawahn`, a direct claimed
preparation of the preexisting public YouTube transcript produced four
naturally generated, enriched LearningObjects. A disposable authenticated
learner import reached one through the exact 6A-5 Concept endpoint.

A separate public TEDx YouTube import created a new global Video and 197
persisted transcript segments, then dispatched learning preparation. An
isolated in-process Celery memory worker completed a reimport retry: the
video remained watch-ready while learning was pending, and reached `ready`
with three usable enriched objects. Eight raw LearningObjects were created;
five partial enrichment failures remain internal, and the learner transcript
exposes only the three usable occurrences. A naturally generated occurrence
returned contextual meaning through the 6A-5 endpoint. Duplicate task
delivery returned `not_claimed` after readiness. All disposable learner
accounts/associations were removed; real global public Video/Concept/
LearningObject content was retained rather than deleting shared content.

At the earlier 6A-6B gate, the then-configured development Redis hostname did
not resolve, even outside the sandbox. The in-process memory transport proved
background orchestration and API integration, **not** deployment broker
durability. The 6A-6C real-broker outcome and subsequent OpenRouter recovery
are recorded below. The separate semantic-assessment live gate was also rerun
with the development provider and passed without relaxing leakage validation.

## 6A-6B broker recovery gate (blocked)

The normal topology is a FastAPI process publishing Celery tasks to an
external Redis broker, with a separate Celery worker consuming those tasks.
Supabase/PostgreSQL remains authoritative for video, preparation, and
LearningObject state; Redis is transport only. The only broker setting used
by the application is `REDIS_URL` in the backend's ignored `.env` (or its
process environment). There is no configured Celery result backend, and
application code does not consume Celery task results. Both V3 tasks use the
default `celery` queue:

- `deeplingo.process_prepared_video_v3`
- `deeplingo.prepare_video_learning_content`

On 2026-09-24, the configured development Redis hostname failed DNS
resolution both inside and outside the execution sandbox. Therefore TCP,
TLS, authentication, and PING could not be tested, and no real-broker worker
or fresh-import smoke was run. The endpoint may have been removed or its
hostname may be stale; deletion cannot be confirmed from DNS alone. No
replacement broker credentials were available in the process environment,
and Docker's local daemon was stopped. No external infrastructure was
provisioned, no broker URL was hardcoded, and the dead URL was not treated
as a successful configuration.

For a developer-owned replacement, set `REDIS_URL` locally to the Redis
service's actual authenticated URL, including the provider-required `redis`
or `rediss` scheme, hostname, port, and database. Keep it in the ignored
backend `.env` or a secret-injected environment variable, never in source,
Flutter, learner DTOs, or logs. The same setting must reach the FastAPI
producer and the worker. Validate DNS, TCP, TLS (if applicable), credentials,
and PING without printing the URL. Then start the worker in its own terminal
with `celery -A app.core.celery:celery_app worker --loglevel=info --pool=solo`
on Windows, and start FastAPI in a different terminal with
`uvicorn app.main:app --reload`. Confirm broker connection and both V3 task
names in the worker startup/inspect output before importing a *new* public
YouTube video via an authenticated learner request. Capture sanitized
producer, worker-received, and authoritative database-state evidence.
Only that real-broker sequence can close 6A-6B.

Test-only eager or memory transport remains acceptable for unit/integration
tests, but it is not a development deployment substitute. The stranded
`processing` recovery and DB-to-broker transactional gap remain deferred;
neither an outbox nor a lease/reaper was added in this round.

## 6A-6C real broker verification (historical blocked attempt)

On 2026-09-24, an authorized replacement `REDIS_URL` was present in the
ignored development `.env`. Its hostname resolved, the TCP connection and
authenticated Redis PING succeeded, and a separate Windows Celery worker
connected using the normal entrypoint. It registered both V3 tasks on the
default `celery` queue; no result backend was configured. A separate
FastAPI process served the authenticated learner API. Neither eager mode nor
an in-process worker was used.

A disposable authenticated learner imported a previously absent public
YouTube video. The API returned `accepted` and `pending`. The separate
worker received `deeplingo.process_prepared_video_v3`, completed it, and
persisted one original transcript with 147 segments. The API then observed
content `ready` while learning entered `processing`; the worker separately
received `deeplingo.prepare_video_learning_content`. This establishes the
producer → external Redis → separate worker → authoritative DB path.

The configured Gemini extraction provider then returned repeated HTTP 429
responses. After the existing bounded task retries, authoritative video
state was `processing_status=transcript_ready`, `learning_status=failed`,
`learning_failure_code=preparation_incomplete`, and usable
`learning_object_count=0`. Six raw LearningObjects survived, but none counted
as usable, learner-visible content. Therefore no natural Concept
interaction or learning-`ready` result was possible. No semantic contract
or enrichment validation was weakened.

One real-broker redelivery of the same terminal preparation task was received
by the worker and returned `not_claimed`; raw LearningObject count stayed
six. The worker was stopped and restarted once and reconnected to Redis.
The disposable learner and Library association were deleted; a read-back
showed zero associations for the new global video. The public global video
and its transcript/partial objects were retained. Redis credentials were
not written to source, documentation, Flutter, or API DTOs. The broker URL
was redacted in captured worker output, and neither the full URL nor its
password was found in the application log.

At this 6A-6C checkpoint, 6A-6 was **not fully proven**. The later recovery
gate below supersedes that readiness assessment. No Gemini 429 justified a
grounding, enrichment, or semantic-contract relaxation.

## OpenRouter development recovery and final real-broker gate

On 2026-09-24, the development runtime explicitly selected
`nex-agi/nex-n2.5-mini:free` through the existing OpenAI-compatible adapter.
The free model is development-only; no production provider was selected.
Strict structured output, grounded extraction, enrichment, translation and
sentence-build positive/negative/injection live cases, and the guarded
database-backed semantic smoke passed under the existing schema and leakage
rules. See the backend provider qualification report for the separate model
gates and timeout/quota limits.

The authorized Redis broker passed authenticated PING. A separate Celery
worker connected, registered both V3 tasks, and consumed from the default
queue. A separate FastAPI process accepted a disposable authenticated
learner's import of a previously absent public YouTube video. The worker
received `deeplingo.process_prepared_video_v3`, persisted one original
transcript with 158 segments, and completed content processing. It then
received `deeplingo.prepare_video_learning_content`; the API progressed
through content `ready`/learning `processing` to learning `ready` with ten
usable, naturally generated and enriched LearningObjects. The worker used a
development-only six-segment cap for this free-tier smoke; the normal
production default remains twenty. Neither eager mode nor an in-process
worker was used.

The learner transcript exposed ten trusted occurrences. One naturally
generated exact-span, Concept-bound occurrence returned HTTP 200 from the
Concept endpoint with contextual meaning and exact source context. A
read-back confirmed its prepared explanation was nonempty. A
deliberate duplicate broker delivery returned `not_claimed`; the persisted
LearningObject count remained ten. Disposable learner credentials and the
Library association were removed. The public global video, transcript,
Concepts, and LearningObjects were retained as shared content. No fixture
seeding, provider fallback, or schema weakening was used.

6A-6 is **fully proven with debt** for this development topology. The
database-to-broker transactional gap, stranded-`processing` recovery, free
provider capacity, and preparation for support languages beyond `vi` remain
deferred. A funded production provider still needs separate qualification.

## 6A-7 handoff

Session entry must select only video-scoped, source-grounded objects whose
enrichment exists in the learner's support language. It must not infer
practice readiness solely from transcript readiness or the global `ready`
flag. Define language coverage, provider recovery, and an owner-authorized,
server-selected Learning Session entrypoint before adding a Practice button.
