# ADR-016 — Gemini YouTube-URL Transcription as a Content Transcript Source

## Status

ACCEPTED, 2026-10-11, by the project owner for development; proposed 2026-10-10 and
revised 2026-10-11 with a second benchmark round. Accepted languages: **English**
(2026-10-11) and **Chinese** (2026-10-11, amendment below). A deployment using this
source rejects other languages as unsupported content until their benchmark coverage
listed in Consequences passes; there is no caption fallback.

Amendment 2026-10-11 (owner decision: develop English and Chinese in parallel):
Chinese is accepted on the round-2 evidence (two videos, 99.9% text recall). Timing
accuracy for Chinese is not yet measured because those references were on-screen text;
it is re-measured when verbatim Chinese captions are available. The accepted set lives
in code as `GEMINI_TRANSCRIPTION_QUALIFIED_LANGUAGES`; configuration
(`CONTENT_TRANSCRIPTION_LANGUAGES`) may enable only a subset of it, and a language is
added to the set only together with its benchmark evidence in this ADR. Japanese and
Korean are the next candidates. With more than one enabled language and no declared
YouTube audio language, admission identifies the spoken language from the first clips
with speech (at most three) using the unchanged `youtube-transcription-v1` request;
the transcript stage still verifies the whole video. Gemini may transcribe Chinese in
traditional characters; dictionary lookup (ADR-017) uses simplified forms, so such
items become `ai_unverified` until a traditional-to-simplified step exists. Evidence below is development benchmarking, not release
qualification.

## Context

Content ingestion reads YouTube caption tracks through `youtube-transcript-api`
(`modules/content/infrastructure/youtube.py`). On 2026-10-09 the first cloud
deployment (GCP Compute Engine VM, `asia-southeast1`) succeeded end to end except
transcript acquisition: YouTube returned `RequestBlocked` for every video after an
initial success, Cloudflare WARP egress was also blocked, and the library's
maintainers document that most cloud-provider IPs are blocked. A residential IP
also received `IpBlocked`/HTTP 429 after a few dozen caption requests. The block
then classified as permanent `content_unavailable`, so the import could not be retried.

Options rejected or deferred:

- Residential proxy or a third-party transcript API: works, but still automated
  caption extraction, adds a paid vendor and, for the API option, loses the
  manual/auto-generated flag that original-language detection relies on.
- Clients fetching captions and posting text: browsers are blocked by CORS, and
  backend-accepted client text would let one user poison shared global content and
  inject into preparation prompts. Contrary to backend-owned trusted content.
- YouTube Data API `captions.download`: requires edit permission on the video.
- Running the worker on a residential machine: not a production topology.
- `gemini-3.5-transcribe`: rejects YouTube URL input ("Image input modality is
  not enabled for this model"); audio download from the cloud is blocked too.

The Gemini API accepts a public YouTube URL as video input and fetches it on
Google's side ([video understanding](https://ai.google.dev/gemini-api/docs/video-understanding)),
so no YouTube request leaves DeepLingo infrastructure. The feature is documented as
preview; the free tier allows 8 hours of YouTube video per day.

## Decision

1. **New transcript source, selected by backend configuration.** Content gains a
   transcript-source port it owns; the existing caption adapter and a new
   Gemini YouTube-URL transcription adapter implement it. Bootstrap selects exactly
   one source per deployment. There is no silent fallback between sources; an
   ordered fallback needs its own decision. Clients cannot choose or influence it.
2. **Native Gemini transport, narrow and content-owned.** The OpenAI-compatible
   `LLMProvider` cannot carry a YouTube `file_data` part, so the adapter calls the
   native `generateContent` endpoint through httpx. Key, model and timeout come only
   from backend settings; the transcription model is configured separately from the
   preparation/activity models (`gemini-3.5-flash-lite` scored worst for this task).
   The proposed default is `gemini-3.6-flash`; `gemini-3.8-flash` is the evaluated
   alternative.
   The adapter sends only the public watch URL, clip offsets and a versioned prompt.
3. **Request shape (prompt `youtube-transcription-v1`).** Fixed 60-second clips via
   `video_metadata` offsets; verbatim transcription in the spoken language; timestamps
   as `MM:SS.s` relative to the clip; strict response schema
   `[{start, end, text}]`. Absolute times are clip offset plus relative time.
4. **Fail closed.** Reject a clip whose response is non-200, not `STOP`, off-schema,
   empty for non-silent audio, or has timestamps outside the clip or reversed. Retry a
   clip a bounded number of times; if any clip still fails, the whole transcript
   fails, with no gapped transcript persisted. Provider 429/5xx/timeout/schema
   failures are transient provider failures under ADR-012 budgets, never
   `content_unavailable`. Private, unlisted or unavailable videos are permanent.
5. **Original language.** The caption-list heuristics are unavailable with this
   source. The first clip's response also returns the spoken language, constrained
   to the supported-language enum; an unsupported or inconsistent answer fails
   closed. Translated tracks are not produced by this source.
6. **Provenance without schema change.** Persist with `source = 'ai'` (existing
   `v3.content_source` value) and `provider_metadata` recording method
   (`gemini_youtube_url`), requested model, returned `modelVersion`, prompt version
   and clip length. Google auto-redirected `gemini-3.5-flash` to `gemini-3.6-flash`
   without client changes, so the returned version is the attributable one.
7. **Grounding is unchanged.** The stored AI transcript becomes the authoritative
   original transcript for exact-span LearningObjects (ADR-005); its text is
   immutable once linked. Preparation, extraction, leakage and injection checks
   apply to it exactly as to captions. Transcription output is content, never learner
   state.
8. **Duration bound of 15 minutes.** Videos longer than 15 minutes are rejected
   before any transcription request, as a permanent, safely worded unsupported-video
   result. oEmbed metadata has no duration, so the duration comes from the official
   YouTube Data API `videos.list` (`contentDetails`, API key held only by the
   backend, 1 quota unit per call); an unknown or unparsable duration fails closed.
   Changing the bound is a configuration change backed by a new benchmark at the
   new length.

   Amendment 2026-10-20 (owner decision M2 D5: try 5/10/20/60 minutes, cap at 60 until
   measured): `CONTENT_MAX_VIDEO_SECONDS` may be configured up to 3600 seconds so the
   benchmark at 20 and 60 minutes can run on development; the default stays 900 seconds
   (15 minutes) until that benchmark passes and records accuracy, time within the
   transcription deadline and worker lease, and cost (about one request per minute, so
   roughly $0.70 at promotional prices for 60 minutes). Task time limits and leases are
   unchanged.
   Amendment 2026-10-21 (owner decision, on the M2.2 benchmark phases A, B and C-local recorded
   in Consequences round 3 and the [benchmark plan](../../archive/legacy-plans/product/M2_LONG_VIDEO_BENCHMARK_PLAN.md)):
   the default of `CONTENT_MAX_VIDEO_SECONDS` is 1200 seconds (20 minutes). The accuracy evidence
   is English only (every sample up to 27 minutes passed after the reference correction); Chinese
   at this length is not measured. 3600 seconds stays configurable for benchmarks only: 60 minutes
   has not passed the accuracy gate (WER 3.19% on one of two runs). A live environment keeps an
   explicit `CONTENT_MAX_VIDEO_SECONDS=900` until the development-environment worker qualification
   (C-dev) passes, and a release with this default must also carry the A26 fix with its migration
   applied first. Leases, task time limits, the transcription deadline and retry budgets are
   unchanged.

9. **Model choice is evidence-based and re-qualified on change.** An evaluation
   harness under `backend/scripts/content/qualification/` compares output with
   human captions (local precision/recall within ±3 s, per-language error rates,
   clip failure rate) using cached references. A model or prompt change requires a
   new harness run before it is configured anywhere.

## Consequences

- Round 1, 2026-10-10: five videos (English 1, Chinese 2, Japanese 2; human YouTube
  captions as reference), 60 s clips, local F1 within ±3 s. `gemini-3.6-flash`
  (requested as `gemini-3.5-flash`, which Google auto-redirects) 90.0% and 90.1% on
  two runs; `gemini-3.8-flash` 90.4% and 85.3%; `gemini-3.1-flash-lite` 84.6% (one
  run, shutdown announced for 2027-05-07); `gemini-3.5-flash-lite` 60.0% and 63.3%.
  5 of 266 clips (1.9%) failed. Whole-video requests drifted by tens of seconds;
  clipping fixed timing. Two Japanese/Chinese references were abridged or repeated
  lines, which lowers every model's score on them.
- Round 2, 2026-10-11: nine videos of at most 15 minutes, 82 minutes in total, with
  references read from cached legacy `public.subtitles` rows on the development
  project instead of YouTube, because the benchmark host's IP had been rate-limited.
  English (seven videos with human-style, punctuated captions), mean F1 within
  ±3 s (lowest video): `gemini-3.6-flash` 98.9% (97.5%), word error 1.9%;
  `gemini-3.1-pro-preview` 98.8% (97.0%), 2.5x slower; `gemini-3.8-flash` 95.7%
  (87.8%), 97.1% (95.1%) and 95.1% (89.8%) on three runs, word error about 3%, so its
  variance is mostly timing. Chinese (two videos whose captions read as on-screen
  text, so only text recall is meaningful): `gemini-3.6-flash` 99.9%. Every response
  reported the requested model as `modelVersion`. 4 of 440 clips (0.9%) failed
  (three client timeouts, one 503); the one degraded Chinese result came from
  missing clips, which Decision 4 turns into a failed transcript rather than a gap.
- Proposed default `gemini-3.6-flash`: best and most consistent in both rounds
  (three runs). Risk: Google labels it previous generation, so it may be retired
  before `gemini-3.8-flash`; retirement triggers a harness run and a configuration
  change, not code. `gemini-3.1-pro-preview` adds latency and preview status for no
  measured gain.
- Acceptance still requires references for the remaining active languages
  (Japanese, Korean, Vietnamese, Thai, Arabic, Hindi, Russian, and Chinese with
  verbatim captions), videos of at most 15 minutes, at least two runs of the default
  model, cached once and scored offline.
- Accuracy is roughly 90%, not caption-exact: fillers, spelling variants,
  kanji/kana choices and clip-boundary words differ, and errors propagate into
  Concepts and LearningObjects. Clients should label AI transcripts as such; that
  is a separate client task.
- Measured usage for `gemini-3.6-flash` (seven English videos, 69 minutes) is about
  5,600 input, 730 output and 1,280 thinking tokens per video minute; thinking is
  billed as output. At 2026-10-11 promotional prices ($0.75 / $3.75 per million) that
  is about $0.012 per minute, about $0.023 at list price. An earlier estimate of
  $0.007 per minute omitted thinking tokens. The adapter now records requests and
  prompt, output and thinking tokens of every billed attempt in logs and in the
  track's `provider_metadata.usage`.
- Thinking cannot be reduced for this task. With `thinkingLevel` `minimal`, 6 of 7
  videos failed clip validation (30 rejected responses, mostly invalid timestamps);
  with `low`, 5 of 7 failed (23 rejected); the default passed 7 of 7 at 98.9% mean
  F1 with no rejected response. `AI_TRANSCRIPTION_THINKING_LEVEL` therefore stays
  empty (model default) and a level may only be configured after a new benchmark. Free-tier data may be used by Google; inputs are public videos only.
  The YouTube URL feature is preview: limits and pricing can change.
- Each import makes about one request per video minute, so the 15-minute bound
  caps one transcription at about 15 clip requests and about $0.18 at promotional
  prices ($0.35 at list price). Longer videos are a product limitation until separately benchmarked.
  The duration lookup adds a YouTube Data API key to backend configuration.
- Round 3, 2026-10-20 (M2.2 long-video benchmark phase A, English only, owner approved;
  [plan](../../archive/legacy-plans/product/M2_LONG_VIDEO_BENCHMARK_PLAN.md)): `gemini-3.6-flash` (returned version
  `gemini-3.6-flash`, API version `3.6-flash-07-2026`), prompt and clipping unchanged, thinking at
  the model default, adapter called directly, no database writes. References are cached human-style
  captions on development (`tnBQmEqBCY0` rejected as auto-generated). Scorer: maximum one-to-one
  local F1 within ±3 s and exact token Levenshtein WER (apostrophes normalized). Results per video
  (minutes, F1, WER, seconds, USD): 6.1 min 97.7% / 2.85% / 22 s / $0.073; 10.5 min 99.3% / 1.27% /
  38 s / $0.140; 17 min 98.0% / 2.87% / 52 s / $0.188; 58.6 min run 1 97.7% / 3.18% / 198 s / $0.663;
  58.6 min run 2 97.6% / 3.31% / 190 s / $0.702 (run 1 vs run 2 differ by 1.40% WER). Every video
  completed with no gap; 2 of 156 requests were retried (1.3%); about $0.0115 and 1,200 thinking tokens
  per video minute. Against the pre-registered criteria (F1 ≥ 97%, WER ≤ 3%, ≤ 720 s for 60 minutes,
  ≤ $1 per hour) every video passes except WER at 58.6 minutes in both runs. Most of that excess is
  style rather than mishearing: spelling variants (grey/gray, licence/license, proper names), split or
  joined words, digits versus words, and fillers the edited captions omit; with a lone quote mark not
  counted as a word, WER is 2.97% and 3.21%. Under the plan's fallback rule this supports a 20-minute
  bound, not 60; no default is changed here. Chinese, persistence and region preparation (phase B) and
  the real Celery worker (phase C) are not covered. A first attempt the same day stopped after two
  videos on a harness bug (gzip decoded twice), not a provider failure.
- Round 3 top-up, 2026-10-20 (owner approved; same model and harness, scorer v2, cap $3, no database
  writes), two videos around 20 minutes because the development cache has none of 19-22 minutes with
  trustworthy captions: 27.2 min (`DxL2HoqLbyA`) F1 98.9% / WER 1.47% / 84 s / $0.317 passes; 18.2 min
  (`VbeM8Lf7s5A`) F1 97.7% / WER **3.61%** / 53 s / $0.190 fails the pre-registered WER bound. Its
  reference turned out to carry caption labels that are not speech (`[Narrator]`, `(calm instrumental
  music)`, `(audience laughs)` in 14 segments), which the reference screening missed (it looked only
  for `[music]`-style tags); with those labels removed, as a sensitivity figure only, WER is 2.60%. No
  request was retried; $0.51 charged. This does not verify a 20-minute bound on its own: one sample
  passes and the other fails on a reference defect.
- Round 3 after reference correction, 2026-10-20 (no Gemini call, no database write; the original
  results above stand). Every reference was searched for bracketed, parenthesized, music-note and
  speaker-prefix text; only exact strings confirmed as not spoken were removed (reference v2): music
  cues `[♪ INTRO]`/`[♪ OUTRO]` (10.5, 17 and 58.6 min), speaker tags `[Narrator]`, `[Narrator 2]`,
  `[Steve]`, `[News Reporter]` and sound descriptions `(audience laughs)`, `(laughs)`,
  `(calm instrumental music)`, `(upbeat instrumental music)` (18.2 min); bracketed text that is read
  aloud stays (the court-case title "(One Moon Rock)" at 58.6 min). Of 30 removed labels, the saved
  model transcript has none near its position (one "Steve" match is the narration "Steve Jobs's
  comparison" four seconds later). Saved transcripts rescored with scorer v2 and reference v2,
  thresholds unchanged (F1 ≥ 97%, WER ≤ 3%): 6.1 min 98.1% / 2.46%; 10.5 min 99.3% / 1.17%; 17 min
  98.0% / 2.80%; 18.2 min 98.2% / 2.36%; 27.2 min 98.9% / 1.47%; 58.6 min run 1 97.9% / 2.96%,
  run 2 97.7% / **3.19%**. After the correction, every sample up to 27 minutes passes, and 60 minutes
  still fails on run 2.
- This is ingestion of public video audio by a configured provider, not learner
  speech: ADR-014 is unchanged, and no learner audio is processed or stored.
- Not decided here: residential proxies, client-submitted transcripts, a caption-
  first fallback chain, translations, release-environment qualification under the
  [AI provider policy](../AI_PROVIDER_POLICY.md), and terms-of-service review, which
  remains an owner decision.
- Reversal: switch the configured source back to captions. Existing `source = 'ai'`
  transcripts remain distinguishable for review or targeted cleanup that preserves
  shared content rules.

See [architecture](../ARCHITECTURE.md), [data authority](../DATA_AUTHORITY.md),
[ADR-010](010-durable-content-work-delivery.md) and
[ADR-012](012-bounded-content-retry-policy.md).
