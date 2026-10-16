# ADR-018 — Voice Companion with Learner Memory

## Status

ACCEPTED by the project owner, 2026-10-12. Drafted on the owner's decisions of 2026-10-12:

- the companion is **voice** from its first version;
- first target learners are **absolute beginners** (CEFR A1 / HSK1) with Vietnamese as
  support language;
- speech synthesis starts with **Azure** but must stay replaceable;
- the companion **remembers the learner** across sessions;
- it can be **opened from anywhere** in the app;
- **realtime voice** is planned, after the turn-based version.

Each phase below needs a live qualification on the development project before it is
enabled anywhere, and the memory phase needs an authorized migration.

Implementation status (2026-10-12): phase 1 backend is implemented (`companion-turn-v1`,
routes, Azure TTS adapter, signed tickets, three entry points) with unit and API tests; web
and Flutter screens follow. Implementation notes: the reply guidance is 12 words / 20
characters with a hard bound of 18 / 30 so a slightly long but correct reply is not
discarded; a correction always comes with `next = retry`; items with the same text are
offered once; ticket replay protection is process-local (like the rate limiter).
Qualification (development project, `scripts/learning/qualify_companion.py`, Azure-synthesised
beginner answers with mistakes): English video "Neil's difficult summer job" and Chinese
video "我的一天", three turns each — every turn passed the contract, replies reacted to the
learner and asked a new question, the English correction quoted the learner exactly
("I work in farm. I pick bean."), reply audio was ready on every turn, and latency was
3.5–6.6 s per turn (transcription, model and synthesis). Web and Flutter screens are
implemented as well.

Phase 2 status (2026-10-12): implemented end to end. Migration
`20261012150000_learner_companion_memory_adr018` (applied to the development project only)
adds `v3.learner_companion_settings` and `v3.learner_companion_memory` with RLS (own-row
reads, server-only writes). Notes are proposed once per session by `companion-memory-v1`
(on close, or `POST /learner/me/companion/finish` when the learner leaves after speaking);
quotes must be the learner's exact words and a recurring error needs one; practised items
are counted deterministically from items the learner used. Clients show the consent card
on the first conversation and a memory page (view, delete one/all, turn off = delete all).
Qualification (`scripts/learning/qualify_companion_memory.py`, development project, two
sessions with Azure-synthesised answers): notes were stored in Vietnamese with diacritics,
the recurring error quoted the learner exactly ("I work in farm last summer."), no guessed
preference was kept after the prompt fix, the next opening built on the remembered interest
("Do you like to play football on your holiday?"), and cleanup restored the learner's
consent state. Phase 3 is not started. A draft privacy notice
([PRIVACY_NOTICE.md](../../product/PRIVACY_NOTICE.md), web `/privacy`, app Privacy screen) and
a learner data export (`GET /learner/me/export`: download on web, copy in the app) exist since
2026-10-12; the notice still needs a contact address and a legal review before memory reaches
learners other than the owner.

This ADR extends [ADR-014](014-speaking-practice.md) and does not replace it: the
companion is practice. Counting what a learner says to the companion as Evidence
(product vision phase P4) needs a later ADR.

## Context

The [product vision](../../product/PRODUCT_VISION.md) (section 6) describes a companion
that plans with the learner, talks about what they watched, opens a four-step hint
ladder on request (open question → learned words → sentence frame with reason → model
sentence, after which the learner always says it again in their own words), develops
sentences, and prompts self-correction before recasting.

Building blocks already exist:

- ADR-014 speech path: 16 kHz mono PCM WAV upload, server transcription with a structured
  LLM call (`speaking-transcription-v1`), ownership rechecks, in-memory audio, HMAC-signed
  session tickets, grounding in the learner's prepared Library occurrences, per-learner
  rate limits, Azure Speech REST for pronunciation.
- ADR-017: prepared occurrences carry dictionary-grounded meanings with provenance.
- Learner data: ConceptMastery and ReviewState say what a learner has met and how well,
  and which Concepts are due. The companion may read these, never write them.

Absolute beginners need time to plan, short scaffolded turns, prompts before recasts and
support in Vietnamese. Speed matters less than clarity for them, while more advanced
learners will want natural, interruptible conversation.

Voice loop options:

| Option | Latency per turn | Cost | Fit | Main risks |
| --- | --- | --- | --- | --- |
| A. Turn-based: record one utterance, server transcribes, a text model answers with a strict structure, server synthesises speech | about 3–6 s | lowest | best for A1: time to think, text, hints, Vietnamese | slower feel |
| B. Realtime native-audio model, streamed both ways, interruptible | under 1 s | highest, billed per audio minute | best for A2+ fluency practice | provider session from the client or an audio relay; free-form output that cannot be validated before the learner hears it |
| C. On-device recognition and synthesis | 1–3 s | lowest | uneven by device, language and accent | breaks ADR-014 server-side speech; inconsistent quality |

## Decision

### Shared design

1. **One companion capability, two voice modes.** A `CompanionSession` has a mode:
   `turn_based` (phase 1) or `realtime` (phase 3). Both share the context builder
   (decision 4), the learner memory (decisions 9–12), the pedagogy policy (decision 6) and
   the authority rules (decision 2). Option C stays out.
2. **Practice only.** No Attempt, Assessment, Evidence, mastery, skill, ReviewState, FSRS
   or completion change (ADR-014 decision 1). Memory (below) is companion context, not
   learner state, and no pedagogical authority reads it.
3. **Owners and placement.** The conversation runtime is a `learning` capability next to
   shadowing and JAM (`modules/learning/{domain,application}`, speech adapters in
   `modules/learning/infrastructure/speech`, composition in `bootstrap/wiring/speaking.py`).
   Learner memory belongs to the `learner` module (learner-owned profile data), exposed
   through `learner/contracts.py` and consumed by `learning` through its own ports. No
   module reads another's tables.
4. **Opened from anywhere; the server builds the context.** The client starts a session
   with an entry point and selectors only:
   - `video` (a Library item the learner owns; topic and items from that video),
   - `review` (Concepts due for the learner, with their prepared occurrences),
   - `home` (a topic the server picks from the learner's recent videos and memory).
   The server resolves selectors with ownership checks and assembles the turn context:
   topic, up to about 12 offered learning items with dictionary meanings, a read-only
   projection of which items are new or practised, the level band, relevant memory notes
   (decision 10), turn history and requested hint level. Clients never send free text that
   becomes prompt context; the only learner text is the server's own transcript.
5. **Dialogue policy, not an autonomous tool agent (v1).** The model does not browse or
   call tools in phase 1; the server decides what it sees each turn. Tool use (for example
   looking up an extra dictionary sense or scheduling a review suggestion) is limited to
   server-defined, read-only functions in phase 3 and to a later planner ADR beyond that.
6. **Level policy.** For A1/HSK1: one idea per question, mostly known words, at most 12
   words (zh: 20 characters) per reply, the Vietnamese line always available, hints opened
   by the learner, self-repair prompts before recasts, at most one correction per turn,
   praise for any attempt. Bands for A2 and above are added later as prompt and bound
   changes; the band comes from the learner profile and is shown to the model, never
   chosen by the client.
7. **Speech providers behind ports.** `SpeechRecognizer` (existing transcriber) and
   `SpeechSynthesizer` (new) are learning-module ports with one configured implementation
   each, selected in bootstrap from settings
   (`COMPANION_TTS_PROVIDER=azure`, voices per language, speaking rate). Phase 1 uses
   Azure Speech REST text-to-speech with the existing `AZURE_SPEECH_KEY` and
   `AZURE_SPEECH_REGION`, neural voices for en, zh and vi and a slower rate for A1.
   Replacing Azure (for example by a Gemini speech model) is a new adapter plus a
   configuration change and a qualification run; no domain or client change. No silent
   fallback between providers; synthesis failure returns text with
   `audio_status = unavailable`.
8. **Bounds and fair use.** Utterances at most 15 s; sessions at most 30 turns (raised from 20 on
   2026-10-14 after the owner's first sessions hit the limit; about 25 minutes); per-learner sliding-window limits sized for generous use rather than a daily
   wall; realtime minutes have their own limit. Provider failure is never reported as
   learner failure.

### Learner memory

9. **What is remembered.** A small, structured, learner-owned memory, never raw audio and
   never full transcripts:
   - `interest`: topics the learner enjoyed or asked about;
   - `recurring_error`: a short pattern note with one example quote from the learner's own
     transcript (for example word order in questions);
   - `practised_item`: Concept IDs the learner used in conversation, with counts;
   - `preference`: how the learner likes to be helped (more Vietnamese, slower speech);
   - `session_summary`: one or two sentences per finished session.
   Each note records source session, creation time and the model and prompt version that
   proposed it.
10. **How memory is written and read.** At the end of a session one structured call
    (`companion-memory-v1`) proposes notes; the server validates them (enum kinds, offered
    Concept IDs only, exact quotes, length bounds) and stores them. Reading is server-side:
    the context builder selects at most a few relevant notes per session. Notes are context
    for the companion only; they never change scores, mastery, review or progression.
11. **Consent, control and retention.** Memory is opt-in: the first session asks whether
    the companion may remember, in Vietnamese, with what is kept. Learners can view each
    note, delete one or all, and turn memory off (which deletes stored notes). Notes expire
    after 180 days; at most 200 per learner and language, oldest dropped first. Deleting a
    learner deletes their memory. These rules are part of the privacy notice.
12. **Storage.** A learner-owned table (for example `v3.learner_companion_memory`) created
    by a forward-only migration with RLS so a learner can only read their own rows, and
    service-side writes with ownership checks. The migration is a separate authorized task;
    until it lands, phase 1 runs without memory.

### Phase 1 — turn-based voice

13. **Turn loop.** Push-to-talk, one utterance per turn. The client uploads WAV with a
    signed session ticket; the backend transcribes, makes one structured text-model call,
    synthesises the reply and returns transcript, reply, Vietnamese line, hints and audio.
14. **Turn contract** (`companion-turn-v1`, versioned, with contract tests). The model
    returns only `reply`, `reply_support` (Vietnamese), `hints` (the four ladder levels,
    level 2 limited to offered item IDs, level 4 one model sentence), an optional
    `correction` `{quote, suggestion, note_support}` whose `quote` is an exact span of this
    turn's transcript, `used_item_ids` (offered items the learner used) and `next`
    (`continue`, `retry`, `close`). Extra fields are forbidden; unknown IDs, inexact quotes
    or over-long replies reject the output; one bounded retry, then the turn fails closed
    with the transcript and a safe "try again" message.
15. **Session state.** Turn history (the whole session, at most 30 turns), entry point, offered items, level
    band and a turn counter travel in an HMAC-signed, learner-bound, short-lived ticket
    with a nonce, so an old ticket cannot replay a turn. Same key rules as JAM tickets.
    Since 2026-10-16 (ADR-021 G0b) the server-built video excerpt (at most 600 characters) travels
    in the same ticket, so a turn no longer re-reads the transcript; the Library row that proves
    ownership is still read on every turn. Tickets issued before that change carry no excerpt and
    continue without one until they expire.

### Phase 2 — memory

16. Add the migration, the memory contract and the consent, view and delete screens; turn
    memory on for the companion only.

### Phase 3 — realtime voice

17. **Server-relayed realtime.** Clients open an authenticated WebSocket to the backend;
    the backend opens the provider's realtime session (for example a Gemini Live
    native-audio model) and relays audio both ways. Provider keys and ephemeral tokens
    never reach clients, the server injects the same context and memory, and the server
    can end the session at the bounds. A client-direct provider session would need a
    separate decision.
18. **Validation in realtime.** Spoken output cannot be validated before it is heard, so
    the realtime system prompt is narrower (level policy, topic, no personal data, no
    learner-state claims), hints and corrections arrive through server-defined functions
    whose arguments are validated like the phase 1 contract before the client shows them,
    and transcripts of both sides are checked after each turn for length and policy. A
    policy breach ends the session safely.
19. **Mode choice.** Realtime is offered to learners above A1 first and is a separate,
    measured cost line; turn-based remains the default for beginners.

## Consequences

- New learner routes (added to the learner surface allowlist):
  `POST /learner/me/companion/sessions` (entry point and selectors; returns the first turn
  and ticket), `POST /learner/me/companion/turns` (WAV and ticket),
  `GET/DELETE /learner/me/companion/memory[/{id}]` and a memory consent setting
  (phase 2), and `GET /learner/me/companion/realtime` WebSocket (phase 3).
- Cost per phase-1 turn, to be measured before enabling: one short transcription call,
  one text-model call (about 1.5k input and 300 output tokens) and about 100 synthesised
  characters; roughly a cent or less per turn at 2026-10 list prices. Memory adds one call
  per session. Realtime is billed per audio minute and is measured separately before any
  pricing decision.
- Latency of 3–6 s per turn is accepted for A1; clients show the transcript and reply text
  before audio finishes, with a clear "thinking" state.
- Memory introduces stored personal data: a privacy notice, consent, export/delete and
  retention are required before phase 2 ships to anyone outside the owner.
- Quality is model- and language-specific. Qualification on the development project
  (synthetic and owner-recorded audio, English and Chinese, A1 scripts) checks contract
  validity, reply length, item grounding, exact correction quotes, memory validation and
  refusal/injection behaviour before each phase is configured anywhere.
- Learner speech may contain instructions aimed at the model; transcripts are data, and
  strict contracts limit what an injected instruction can produce. Realtime mode has less
  of this protection, which is one reason it is not the beginner default.
- The process-local rate limiter is not shared across replicas (same caveat as ADR-014);
  realtime sessions hold a backend connection per learner, which matters for the single
  VM topology and the scaling strategy.
- Reversal: remove companion routes, ports and adapters; phase 2 additionally needs a
  forward migration that drops memory data, with learner notice.

See [architecture](../ARCHITECTURE.md), [data authority](../DATA_AUTHORITY.md),
[AI provider policy](../AI_PROVIDER_POLICY.md), [scaling strategy](../SCALING_STRATEGY.md)
and the [product vision](../../product/PRODUCT_VISION.md).
