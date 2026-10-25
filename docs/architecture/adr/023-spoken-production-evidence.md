# ADR-023 — Spoken Production Evidence

## Status

**Deferred, 2026-10-19:** not under consideration during M1 ([STATUS](../../product/STATUS.md)); still PROPOSED.

PROPOSED, 2026-10-17, drafted on the project owner's request to start G7 of the
[companion agent plan](../../product/COMPANION_AGENT_PLAN.md) (product vision phase P4). Not
accepted: no code, schema, policy or configuration has changed. The decisions the owner must make
are in the [G7 plan](../../archive/legacy-plans/product/COMPANION_G7_PLAN.md); the recommendations below become the
decision only when the owner accepts them.

Acceptance would partly supersede [ADR-014](014-speaking-practice.md) decision 1 ("practice only")
for one narrow path, and needs the root [constitution](../../../AGENTS.md) line on Speech updated in
the same approved change. Shadowing, JAM, the turn-based companion and realtime voice stay practice
only.

## Context

ADR-014 made all speech practice only: no Attempt, Assessment, Evidence or learner-state change,
until a separate ADR covers evidence policy, calibration, spoofing and provider uncertainty. The
product vision's ladder of "knowing how to use" a word stops at level 4 (guided use) for learner
state; levels 5–6 (free and transferred use) happen only in speech practice, which counts for
nothing.

What already exists and must not be duplicated:

- Review mode `PRODUCTION_PROMPT` materializes a `SENTENCE_BUILD` activity. A typed answer goes
  through the immutable Attempt writer (ADR-009), the semantic evaluator and `SemanticEvidencePolicy`,
  which accepts PRODUCTION Evidence at confidence 0.7 or more and rejects uncertain, invalid or
  low-confidence judgments.
- Server-side speech adapters (ADR-014): Azure Speech REST for pronunciation and LLM transcription
  with strict schemas.
- `MasteryDimension.SPEAKING` and `PRONUNCIATION` exist but nothing feeds them.

Speech adds risks a typed answer does not have: transcription errors that look like learner
errors (or hide them), audio that is not the learner's own speech (text-to-speech, playback of the
model sentence), and provider scores that are not calibrated for beginners.

## Decision (proposed)

1. **One narrow path.** A learner may answer an existing `SENTENCE_BUILD` activity by voice. No new
   activity type, evaluator, Evidence table or review pipeline. Conversation turns (companion,
   realtime), shadowing and JAM produce no Evidence.
2. **Server transcription becomes the raw response.** The client uploads 16 kHz mono PCM with the
   Attempt's durable `submission_id`. The server first looks up that `submission_id`; an existing
   Attempt is returned without transcribing again. Otherwise it transcribes outside any transaction
   and submits `{"text": transcript}` through the same Attempt writer. A different transcript under
   an existing key is a conflict, never a silent retry. Audio is not stored.
3. **Same judgment, same PRODUCTION Evidence.** The transcript is judged by the existing semantic
   evaluator and policy, unchanged (threshold 0.7, same weight). A spoken answer can earn no more
   PRODUCTION Evidence than the same sentence typed.
4. **SPEAKING Evidence only behind extra gates.** An accepted, correct PRODUCTION judgment also
   yields SPEAKING Evidence at reduced weight when all of these hold:
   - transcription confidence is at or above a calibrated threshold;
   - the target form appears in the transcript;
   - the learner did not open the model sentence for this activity;
   - the transcript is not a near copy of any text shown to the learner;
   - at most one SPEAKING Evidence per Concept per learner per day.

   Any missing signal means no SPEAKING Evidence; it never means negative Evidence.
5. **No PRONUNCIATION Evidence** in this ADR. Azure pronunciation scores stay practice feedback until
   a calibration study on beginner speech exists.
6. **Shadow first.** The spoken path ships with `SPEAKING` decisions computed and logged without
   content (decision, reasons, confidences) but not applied, until the eval in decision 7 passes.
7. **Calibration gate.** Before applying SPEAKING Evidence: a labelled set of spoken answers from
   A1–A2 learners in English and Chinese, judged by a person. The shadow decision must agree with the
   labels at or above the agreed precision. Thresholds are set from this set, not from provider
   documentation.
8. **Provider failure is not learner failure.** Transcription failure, refusal or timeout returns a
   retryable error and creates no Attempt.
9. **Owner only, development only, behind a flag** until a production qualification task.

## Consequences

- One new learner route (spoken Attempt for a session activity), recorded in the learner surface
  allowlist. Transcripts are stored in Attempts like typed answers; the privacy notice must say so.
- Each spoken answer costs one transcription call plus the existing semantic judgment.
- Spoofing is reduced, not prevented: text-to-speech into the microphone can still pass. The
  reduced weight, the daily cap and the rule that SPEAKING never exceeds PRODUCTION bound the harm.
- Reversal: switch the flag off. Evidence already applied stays as recorded history; undoing it
  would need a separate, explicitly authorized learner-state correction.
