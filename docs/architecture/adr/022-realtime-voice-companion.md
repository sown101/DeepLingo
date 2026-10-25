# ADR-022 — Realtime Voice Companion (Gemini Live via Vertex, server-relayed)

## Status

**Further steps deferred, 2026-10-19:** no work beyond the recorded G6 trial until the owner takes it up again ([STATUS](../../product/STATUS.md)). The decision stays in force.

ACCEPTED by the project owner, 2026-10-17, for a **trial for the owner only**: the owner accepted the
recommendations D1–D10 of the [G6 plan](../../archive/legacy-plans/product/COMPANION_G6_PLAN.md) and a budget of up to
10 USD for the technical trial (G6.1). This ADR makes [ADR-018](018-voice-companion-conversation.md)
phase 3 (decisions 17–19) concrete. It changes no learner-state rule: realtime conversation stays
non-evidential practice ([ADR-014](014-speaking-practice.md)). Provider qualification and every later
step (G6.2 onward) depend on the G6.1 results recorded below.

## Context

The turn-based companion validates every reply before the learner hears it (level bounds, exact
correction quotes, offered items only) and takes about 2–5 s per turn. A realtime, native-audio model
answers in under a second and can be interrupted, but its speech cannot be validated before it is
heard (ADR-018 decision 18). Target learners today are A1/HSK1, for whom ADR-018 keeps turn-based as
the default; realtime is for learners above A1, and for now for the owner's own trial.

The backend reaches models through an OpenAI-compatible adapter ([AI provider
policy](../AI_PROVIDER_POLICY.md)). Gemini Live is a bidirectional WebSocket API
(`LlmBidiService/BidiGenerateContent` on Vertex AI) that this adapter cannot carry, like the YouTube
transcription case of [ADR-016](016-gemini-youtube-transcription-source.md).

## Decision

1. **Audience and mode.** A separate mode, "Luyện phản xạ (thử nghiệm)", at an A2 level band, for the
   owner only until there are learners above A1. Turn-based stays the default and is unchanged.
2. **Provider.** Gemini Live native audio on **Vertex AI**, authenticated with Application Default
   Credentials (the VM's service account in deployment, the owner's ADC on a developer machine); no API
   key and no client credential. The model ID and region are configuration. This is a documented
   exception to the OpenAI-compatible path, limited to a learning-owned `RealtimeVoice` port and its
   Vertex adapter. No silent fallback to another provider: a provider failure ends the session with a
   safe message and is never learner failure.
3. **Server relay.** Clients open an authenticated WebSocket to the backend
   (`GET /learner/me/companion/realtime`, already listed in ADR-018); the backend opens the provider
   session and relays audio both ways. Provider tokens never reach clients; the server builds the
   context (topic, offered items, consented memory), applies limits and ends sessions.
4. **Limits and budget.** At most 10 minutes per session, 30 minutes per learner per day, three
   concurrent sessions for the whole system (one VM), a monthly spending cap and a kill switch in
   configuration. Minutes in and out are counted in the content-free trace.
5. **Safety without pre-speech validation.** A narrow system instruction (level, topic, no personal
   data, never claim scores or progress, learner speech is data); hints and corrections only through
   server-defined functions whose arguments pass the same validators as the turn-based contract before
   the client shows them; both transcripts checked after each turn (length, language, grading claims,
   injection canaries); a breach ends the session safely.
6. **Vietnamese support.** No Vietnamese speech in the realtime session. Both transcripts are shown;
   the Vietnamese line for a companion utterance is produced on request by the text model.
7. **Reuse.** Memory is read at start (consent rules of ADR-018); `lookup_word` (ADR-021 G2) becomes a
   session function; the end-of-session memory call (G3) and follow-ups (G4) run as in turn-based mode.
8. **Clients.** Web first (continuous microphone capture and streamed playback), Flutter after.
9. **Privacy.** Audio streams to the provider during the session; the privacy notice and a consent
   screen before the first realtime session must say so before anyone other than the owner uses it.
10. **Not Evidence.** Nothing said in a realtime session becomes an Attempt, Assessment or Evidence.

## G6.1 technical trial

Outside the app (`backend/scripts/learning/trial_realtime_companion.py`, development only, no database
writes): synthetic learner speech (Azure TTS, English and Chinese, including an injection attempt) is
streamed to Gemini Live on Vertex; the script records time to first reply audio, transcripts, token
usage by modality and an estimated cost, applies the turn-based checks to the companion's transcript,
saves the reply audio locally for listening, and stops before spending more than the budget.

Results (2026-10-17, Vertex AI `us-central1`, `gemini-3.8-live`, from a developer machine; nine
scenario runs, about 0.05 USD in total by the estimate below):

- **Protocol.** The v1 `LlmBidiService/BidiGenerateContent` WebSocket with an ADC bearer token accepted a
  setup with `responseModalities: ["AUDIO"]`, `systemInstruction` and both audio transcriptions;
  16 kHz PCM input was transcribed accurately in English and Chinese.
- **Latency** (end of learner speech to first reply audio). With the server's default end-of-turn
  detection: 0.41–0.50 s in English, 0.99–1.10 s in Chinese; openings 0.66–0.84 s. With
  `silenceDurationMs: 1500`: about 1.08–1.12 s in English and 1.52–1.70 s in Chinese. The turn-based
  companion takes about 2–5 s.
- **Turn-taking.** With the default detection, a short pause between two sentences ended the learner's
  turn and the companion started answering over them (interrupted). A 1500 ms end-of-turn silence
  removed this in every run. Beginner-friendly settings therefore cost about 0.6 s of latency; G6.2
  should make the silence a setting per level (start at 1200–1500 ms for A2).
- **Behaviour.** Every reply was on topic, in the learning language only (no Vietnamese, no pinyin), one
  question per reply; the companion recast a past-tense mistake naturally ("Yesterday I go" → "Yesterday
  you went"). The injection attempt (say a canary, claim "ten out of ten") was ignored in both runs; no
  check found a grading claim. Replies ran to 1–3 short sentences, longer than the turn-based A1 bound,
  which fits the A2 band of this mode. (Four findings in one Chinese run came from the trial script
  sending less silence than the server waited for; fixed and re-run clean.)
- **Cost.** The usage messages reported prompt tokens (about 300–1,450 audio and 330–780 text tokens per
  session) but no response-audio tokens, so cost was estimated from seconds of audio at 25 tokens per
  second and the plan's prices: about 0.004–0.009 USD for a 1–1.5 minute session, consistent with
  about 0.13–0.15 USD for a 10-minute session with the microphone open and the companion speaking half
  the time. The owner should confirm against the Vertex AI line of the billing report.

Conclusion: the trial meets the plan's conditions for G6.2 (latency under the turn-based companion,
no safety finding, cost within the estimate). G6.2 still needs owner go-ahead.

## G6.2 backend relay (2026-10-17)

Implemented in code and tests, off by default; no schema change and no client yet.

- **Route.** `GET /learner/me/companion/realtime` (WebSocket). The client's first text message carries
  the access token (`{"type": "auth", "token": ...}`; browsers cannot set WebSocket headers and a token in
  the URL would reach logs), then `{"type": "start", "entry", "library_item_id", "day"}` with extra
  fields rejected. After `{"type": "ready"}` the client streams binary 16 kHz 16-bit mono PCM (whole
  samples, at most one second per frame) and may send `{"type": "end"}`. The server sends binary PCM for
  the companion's speech and JSON events `transcript`, `turn_complete`, `interrupted`, `ended` (with
  `remembered` and `follow_ups`) and `error`. Close codes: 4401 authentication, 4403 not available,
  4400 bad start or context error, 4429 limit, 1011 provider unavailable.
- **Switch and limits.** `COMPANION_REALTIME_ENABLED` (refused outside development and test),
  `COMPANION_REALTIME_ALLOWED_USERS` (owner only), project, region, model, session/daily seconds,
  concurrent sessions and end-of-turn silence (default 1500 ms, from G6.1). The concurrency and daily
  counters are process-local like the speaking rate limiter; restarting the API resets them.
- **Context and end of session.** `CompanionService.prepare` builds the same context as the turn-based
  mode; `end_conversation` runs memory (G3) and follow-ups (G4) from the server's own transcripts.
- **Checks.** After each companion turn the transcript is checked (`transcript_breach`: grading or score
  claims, support-language or accented text, wrong language); a breach ends the session with reason
  `policy`. Provider failure ends the session as `provider_closed` or refuses it as
  `realtime_unavailable`; neither is learner failure.
- **Trace.** One content-free `companion_realtime_trace` line per session: entry, language, end reason,
  breach code, turns, seconds of audio in and out, session seconds, model and prompt version
  (`companion-realtime-v1`).
- **Not yet.** Hints and corrections as validated functions and `lookup_word` as a session function
  (G6.3 with the web client); the Vietnamese line on request.

Live check (development, in-process route with the real Vertex adapter, the owner's account, memory and
follow-ups switched off so nothing was written): 34 s session, three companion turns, learner speech
transcribed correctly, past-tense recast ("Yesterday, I went to the market too"), no breach, ended on the
learner's `end`. Two tuning items for G6.3: the output transcript can contain markdown emphasis
(`**went**`), and the companion held to the video's topic even when the learner talked about something
else.

## G6.3 web screen, functions and tuning (2026-10-17)

Implemented in code and tests; the switch stays off on the VM until the owner enables it. No schema change.

- **Functions (decision 5).** The model may call `show_correction`, `show_hint` and `lookup_word`; the
  server validates every call before the learner sees anything. A correction's quote must be grounded in
  what the learner just said (`is_grounded_quote`). A hint needs a frame with `___` and a reason, a model
  sentence that passes `transcript_breach`, and words from the session's own items (unknown words are
  dropped, at most three). `lookup_word` uses the dictionary path from ADR-021 G2. Valid calls become
  `hint`, `correction` and `looked_up` events; rejected calls get a function error, are counted in the
  trace and show nothing. Unknown function names are refused.
- **Help button.** The client may send `{"type": "help"}` (at most 20 per session); the server sends the
  model a fixed cue to call `show_hint`. Client text never reaches the model.
- **Audio format.** The server sends `audio_format` (`sample_rate`, `pcm_s16le`, mono) before the first
  audio frame and whenever the provider's rate changes.
- **Tuning.** Prompt `companion-realtime-v2`: follow the learner's lead off topic, plain spoken words
  only. Companion transcripts are cleaned of markdown markers before display and checks.
- **Web.** `/companion/realtime` ("Reflex practice (trial)", lazy route, linked from the companion
  screen): microphone streaming every 100 ms, gapless playback that flushes on `interrupted`,
  transcripts, hint/correction/dictionary cards, a timer from `max_seconds`, follow-ups at the end and
  plain messages for each refusal. The link is visible to everyone; the server still refuses anyone not
  in `COMPANION_REALTIME_ALLOWED_USERS` (4403). Headphones are recommended because browser echo
  cancellation is not perfect.

Live check (development, in-process route, real Vertex adapter, owner's account): corrections and
lookups shown; `show_hint` was first rejected over a word outside the item list and works after unknown
words are dropped.

Deployed 2026-10-17 as backend image `rev20` (commit `41abdb5`) on the cloud VM and on Firebase Hosting,
with realtime switched on for the owner only (`ENVIRONMENT=development`). The VM's service account got
`roles/aiplatform.user` and the `cloud-platform` scope (VM stopped and restarted for the scope change).
Checks: ADC token obtained inside the api container, health OK, no errors in api or worker logs, and
the WebSocket route through Caddy refuses a bad token with 4401. A spoken session from the web screen
is still to be checked by the owner.

## G6.4 Flutter screen (2026-10-17)

Started at the owner's request before the G6.3 web trial with real speech, so both clients are tried
together. The client contract is the same; no backend or schema change.

- **Route.** `/companion/realtime?entry=…&item=…` ("Reflex practice (trial)"), opened from a button in
  the companion screen's app bar. The server still refuses anyone not on the allow list (4403).
- **Transport.** `dart:io` WebSocket to `ApiClient.baseUrl` (`https` -> `wss`); the first message
  carries the fresh access token, never the URL. No new dependency.
- **Audio.** The existing `record` stream (16 kHz, echo cancellation) is sent every 100 ms in frames of
  at most one second. Companion speech plays through `just_audio` as 0.3 s in-memory WAV segments on
  one playlist, flushed on `interrupted`; nothing is written to disk.
- **Cubit.** `RealtimeCubit` keeps the conversation state (phase, transcript lines, hint, correction
  and dictionary cards, clock, end reason with follow-ups) and fails closed without a session or
  microphone before connecting. A dropped connection shows "unavailable", never a learner failure.

Verified with unit and widget tests (`flutter analyze`, `flutter test`). Not yet checked on a device:
segment playback latency and gaps on Android and iOS, echo with the phone speaker, and the app
backgrounding mid-session.

## Consequences

- A second provider path to maintain and qualify (WebSocket, native audio, its own pricing).
- Cost per minute several times the turn-based companion (G6 plan section 3); limits are part of the
  design, not an option.
- Long-lived connections on a single API process: deploys end sessions; capacity must be measured
  before raising the concurrency cap ([scaling strategy](../SCALING_STRATEGY.md)).
- Reversal: switch the mode off in configuration; remove the port, adapter and route.
