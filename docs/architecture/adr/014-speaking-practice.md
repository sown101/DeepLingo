# ADR-014 — Non-Evidential Speaking Practice (Shadowing and JAM)

## Status

ACCEPTED, 2026-10-05, for development, on the project owner's explicit request to
implement shadowing on web and mobile and the "Just A Minute" (JAM) speaking idea.
The provider and non-evidential choices below are open to owner revision.
Implemented and unit/contract tested; live provider calls were exercised against the
authorized development project sqlcckgdfxyrepqawahn with synthetic audio only.
No staging/production qualification.
M1 S4 note (2026-10-19): a successful Shadowing assessment now also records that the sentence
was shadowed in the learner's practice log (no score, band, audio or transcript), for the
companion to follow up on. Practice-only status is unchanged; see
[data authority](../DATA_AUTHORITY.md#m1-learning-flow-boundary).
Revisit note (2026-10-11): the [product vision](../../product/PRODUCT_VISION.md) plans
a companion conversation feature and controlled production Evidence (phase P4). That
requires a new ADR; until one is accepted this ADR stands unchanged.

## Context

The legacy app scored shadowing with the Azure Speech SDK and ffmpeg behind an
unauthenticated caller-ID route; 6B-1B retired that router. Canonical documents then
stated that no speech dependency is approved and that speaking/shadowing enum
members do not enable those modalities. The owner now requests shadowing on both
active clients and a one-minute speaking exercise with live hints drawn from the
learner's already-learned vocabulary and grammar.

Speech evaluation is uncertain, provider-specific and easy to spoof from a client.
Learner state (Evidence, mastery, skills, ReviewState, FSRS) has strict authority
and calibration rules (ADR-003, ADR-006) that a new modality must not bypass.

## Decision

1. **Practice only.** Shadowing and JAM are learning-module practice capabilities.
   They create no Attempt, Assessment, AssessmentApplication or Evidence and change no
   mastery, skill, ReviewState, FSRS or completion. Speaking enum members remain
   disabled for review and assessment. Promotion to evidential use needs a separate
   ADR covering evidence policy, calibration, spoofing and provider uncertainty.
2. **Server-side speech only.** Clients upload raw 16 kHz, 16-bit, mono PCM WAV plus
   selectors (Library item, segment, signed JAM ticket). The backend chooses the
   reference text from the learner's own Library video (ownership rechecked on every
   request), calls providers and returns bounded feedback. Clients never run
   authoritative recognition, never submit scores and never receive provider keys or
   tokens.
3. **Providers by configuration.** Pronunciation assessment uses the Azure Speech REST
   API for short audio (`AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION`) through an httpx
   adapter; no native SDK or ffmpeg is required. Verbatim transcription and JAM
   coaching use the configured OpenAI-compatible LLM provider with strict structured
   outputs and versioned prompts (`speaking-transcription-v1`, `jam-plan-v1`,
   `jam-review-v1`). Missing configuration makes the capability unavailable (503);
   unsupported languages return 422. There is no silent provider fallback.
4. **Privacy.** Audio is processed in memory and never persisted or logged by
   DeepLingo. Transcripts and feedback are returned only to the requesting learner and
   are not logged. Provider-side retention follows each vendor's terms.
5. **No schema change.** JAM context (learner, languages, topic, hint matchers)
   round-trips as an HMAC-SHA256 signed ticket with a 20-minute lifetime, bound to the
   learner. The key is `SPEAKING_TICKET_SECRET` (at least 32 characters) or a
   domain-separated derivation of the service-role key; that key never signs tickets
   directly. Topics are a curated server catalog selected by ID, so no client text
   reaches a prompt.
6. **Grounding and fail-closed output handling.** JAM hints come only from prepared
   occurrences in the learner's own Library; model-selected item IDs outside that set
   are dropped. Correction quotes must be exact spans of the verbatim transcript, and
   missed-opportunity IDs must be offered, unused hints. A failed plan degrades to
   trusted items without tips; a failed review returns transcript and deterministic
   metrics with `feedback_status = unavailable`; a failed pronunciation pass omits that
   section. Provider failure is never reported as learner failure.
7. **Bounds.** Uploads are at most 2.6 MB; shadowing at most 60 s (and three times the
   segment length), JAM chunks at most 12 s, JAM reports at most 75 s. Process-local
   per-learner sliding-window limits cap provider-backed requests.

## Consequences

- Five learner routes are added and recorded in the Beta-0 learner surface allowlist:
  `POST /learner/me/library/videos/{id}/shadowing/assessments` and
  `GET .../speaking/jam/topics`, `POST .../speaking/jam/{sessions,live,report}`.
- New code lives in `backend/app/modules/learning/{domain,application}`, adapters in
  `backend/app/modules/learning/infrastructure/speech`, composition in `backend/app/bootstrap/wiring/speaking.py`.
  The legacy `features/shadowing` package stays retired and unmounted.
- Each attempt costs provider calls (Azure audio seconds and LLM tokens). The rate
  limiter is not distributed; multi-replica deployments need a shared limiter.
- Azure pronunciation locales cover en, zh, ja, ko, fr, de, es, it, pt and vi.
  LLM transcription and coaching quality is model-specific and not calibrated;
  outputs are practice feedback, not certification.
- JAM live hints arrive per chunk (about six seconds plus transcription latency),
  not word by word. Chunk boundaries can split words; the final report transcribes
  the whole recording again.
- Reversal: remove the speaking router and bootstrap factories; no data migration is
  needed because nothing is stored.

See [architecture](../ARCHITECTURE.md), [domain model](../DOMAIN_MODEL.md),
[data authority](../DATA_AUTHORITY.md) and the
[JAM product concept](../../archive/legacy-plans/product/JAM_SPEAKING_CONCEPT.md).
