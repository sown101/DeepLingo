# ADR-018 — Voice Companion Conversation (v1, non-evidential)

## Status

PROPOSED, 2026-10-12. Drafted on the project owner's decisions of 2026-10-12: the
companion's first version is **voice**, and the first target learners are **absolute
beginners** (CEFR A1 / HSK1) whose support language is Vietnamese. Nothing here is
implemented. Acceptance by the owner is required before code, and a live provider
qualification (development project only) is required before the feature is enabled
in any deployment.

This ADR extends [ADR-014](014-speaking-practice.md) and does not replace it: the
companion is practice only. Counting what a learner says to the companion as Evidence
(product vision phase P4) needs a later ADR.

## Context

The [product vision](../../product/PRODUCT_VISION.md) (section 6) describes a companion
that talks with the learner about the video just watched, opens a four-step hint ladder
on request (open question → learned words → sentence frame with reason → model
sentence, after which the learner always says it again in their own words), develops
sentences, and prompts self-correction before recasting.

Building blocks already exist:

- ADR-014 speech path: clients upload 16 kHz mono PCM WAV; the backend transcribes with
  a structured LLM call (`speaking-transcription-v1`), checks ownership on every
  request, keeps audio in memory only, signs session context into an HMAC ticket,
  grounds hints in the learner's own prepared Library occurrences and applies
  per-learner rate limits. Azure Speech (REST) is configured for pronunciation.
- ADR-017: prepared occurrences now carry dictionary-grounded meanings in the support
  language, with provenance, so the companion can offer reliable words with meanings.
- Learner data: ConceptMastery and ReviewState say which Concepts a learner has met and
  how well, which the companion may read but never write.

Absolute beginners cannot follow fast, open conversation. Research summarised in the
product vision favours pushed output with time to plan, prompts over recasts, and short
scaffolded turns. Speed and interruption matter less than clarity and support.

Options for the voice loop:

| Option | Latency per turn | Cost | Fit for A1 | Main risks |
| --- | --- | --- | --- | --- |
| A. Turn-based: client records one utterance, server transcribes, a text model replies with structured output, server synthesises speech | about 3–6 s | lowest (text model + short audio + TTS characters) | good: time to think, text and hints on screen, Vietnamese help | slower feel |
| B. Realtime native-audio model (streamed both ways, interruptible) | under 1 s | highest, billed per audio minute | weak for A1: fast, hard to scaffold, harder to ground and validate | client needs a provider session (ephemeral token) or a server audio relay; output is not a validated structure |
| C. On-device speech recognition and synthesis, server text model | 1–3 s | lowest | uneven: device recognisers vary by language and accent | breaks ADR-014 "server-side speech only"; quality differs per device |

## Decision

1. **Turn-based voice loop (option A) for v1.** One learner utterance per turn,
   push-to-talk. Each turn: the client uploads WAV with a signed session ticket; the
   backend transcribes it (existing transcriber, same bounds as ADR-014), produces the
   companion's next turn with one structured text-model call, synthesises the reply
   audio, and returns transcript, reply text, Vietnamese help, hints and audio together.
   A realtime native-audio mode (option B) may follow as a separate premium decision once
   costs are measured; on-device speech (option C) stays out.
2. **Practice only.** No Attempt, Assessment, Evidence, mastery, skill, ReviewState,
   FSRS or completion change, exactly as ADR-014 decision 1. Conversation outcomes are
   shown to the learner and not stored as learner state.
3. **Owner and placement.** The companion is a `learning` module capability next to
   shadowing and JAM: domain rules and prompt contracts in `modules/learning`, the
   text-to-speech adapter in `modules/learning/infrastructure/speech`, composition in
   `bootstrap/wiring/speaking.py`. It reads content and learner data only through the
   learning module's ports and other modules' `contracts.py`.
4. **Server-assembled context, not an autonomous tool agent.** For v1 the "agent" is a
   dialogue policy: the server decides what the model sees each turn — the video's topic
   and transcript excerpt from the learner's own Library item (ownership rechecked), up to
   about 12 offered learning items from that video with their dictionary meanings,
   whether each item is new or practised (read-only mastery projection), the learner's
   level band (A1/HSK1 for v1), the turn history and the hint level requested. The model
   does not call tools or browse; a tool-using planner is P4 work with its own ADR.
5. **Strict turn contract** (`companion-turn-v1`, versioned with contract tests). The model
   returns only:
   - `reply` in the learning language, at most 12 words (zh: 20 characters) for A1;
   - `reply_support` in Vietnamese;
   - `hints`: the four ladder levels for the learner's next answer, each optional, with
     level 2 limited to offered item IDs and level 4 one model sentence;
   - `correction`: optional `{quote, suggestion, note_support}` where `quote` is an exact
     span of this turn's transcript and the note asks the learner to try again before
     the corrected form is shown;
   - `used_item_ids`: offered items the learner actually used;
   - `next`: `continue`, `retry` or `close`.
   Extra fields are forbidden; unknown item IDs, non-exact quotes or over-long replies
   reject the output. One bounded retry, then the turn fails closed with the transcript
   and a safe "try again" message; provider failure is never reported as learner failure.
6. **Level policy for A1/HSK1.** Short questions with one idea, mostly known words, the
   Vietnamese line always available, hints opened by the learner rather than forced,
   prompts for self-repair before recasts, at most one correction per turn, praise for
   any attempt. The policy is prompt content plus server checks (reply length, offered
   items), and is versioned with the prompt.
7. **Speech synthesis by configuration.** A `SpeechSynthesizer` port with one configured
   provider. Proposed default: Azure Speech REST text-to-speech, reusing
   `AZURE_SPEECH_KEY`/`AZURE_SPEECH_REGION`, neural voices per language (en, zh, vi) and a
   slower speaking rate for A1. The server returns audio bytes; clients never receive
   provider keys. If synthesis fails, the turn still returns text (`audio_status =
   unavailable`). No silent provider fallback.
8. **Session state without schema change.** The session (learner, Library item,
   languages, offered item IDs, level band, turn history of at most 12 turns, turn
   counter) travels as an HMAC-signed, learner-bound ticket with a short lifetime, the
   same mechanism and key rules as JAM tickets, extended with a nonce and turn counter so
   an old ticket cannot replay a turn. Learner text in the history comes only from the
   server's own transcripts and replies inside the signed ticket; no client text reaches a
   prompt. Persisting conversations for a learner memory is out of scope (privacy
   decision below).
9. **Privacy.** As ADR-014: audio is processed in memory, never stored or logged;
   transcripts and replies are returned only to the learner and not logged. Only token
   and character counts are logged (`llm_usage`, a new `speech_synthesis_usage`).
10. **Bounds and fair use.** Utterances at most 15 s; sessions at most 12 turns and 20
    minutes; per-learner sliding-window limits as in ADR-014 sized for generous use, not a
    hard daily wall. Topics are the learner's own prepared videos; a video without
    prepared items cannot start a companion session.
11. **Clients.** Web and Flutter add a companion screen reachable from a prepared video:
    push-to-talk recording (reusing the shadowing recorder and WAV encoding), the
    transcript of what the learner said, the reply text with audio playback and replay,
    a "Vietnamese" toggle, and a hint button that opens the ladder one level at a time.
    Clients render only the turn contract; they never decide correctness.

## Consequences

- New learner routes (recorded in the learner surface allowlist):
  `POST /learner/me/library/videos/{id}/companion/sessions` (start, returns the first turn)
  and `POST .../companion/turns` (WAV + ticket). Rate-limited, JWT-bound, ownership
  rechecked per request.
- Cost per turn, to be measured before enabling: one short transcription call, one
  text-model call (about 1.5k input and 300 output tokens) and about 100 synthesised
  characters. Rough estimate at 2026-10 list prices: well under one US cent per turn,
  a few cents per 12-turn session; measured usage is logged and reported in this ADR
  before the feature is enabled.
- Latency of 3–6 s per turn is accepted for A1; the client shows the transcript and
  reply text before audio finishes, and a clear "thinking" state.
- Quality is model- and language-specific. A qualification run on the development
  project (synthetic and owner-recorded audio, English and Chinese, A1 scripts) checks
  contract validity, reply length, grounding of item IDs, exactness of correction quotes
  and refusal/injection behaviour before the feature is configured anywhere.
- Learner speech may contain instructions aimed at the model; prompts treat transcripts
  as data, and the strict contract limits what an injected instruction could produce.
- The process-local rate limiter is not shared across replicas (same caveat as ADR-014).
- Reversal: remove the companion routes, ports and adapters; nothing is stored.

## Open questions for the owner

1. Speech synthesis: Azure (proposed; key already used for pronunciation) or a Gemini
   text-to-speech model (one vendor for everything, pricing and voice quality to measure)?
2. Should a later version keep a short learner memory across sessions (topics liked,
   recurring errors)? That needs storage, consent and retention rules and a new ADR.
3. Entry point: only after finishing a video, or also from the home screen with a
   recently watched video?
4. Realtime voice (option B) as a later premium mode: yes or no?

See [architecture](../ARCHITECTURE.md), [data authority](../DATA_AUTHORITY.md),
[AI provider policy](../AI_PROVIDER_POLICY.md) and the
[product vision](../../product/PRODUCT_VISION.md).
