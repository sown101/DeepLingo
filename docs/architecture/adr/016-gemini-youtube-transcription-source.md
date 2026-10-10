# ADR-016 — Gemini YouTube-URL Transcription as a Content Transcript Source

## Status

PROPOSED, 2026-10-10, awaiting project-owner approval. Not implemented.
Evidence below is exploratory development benchmarking, not qualification.
Acceptance additionally requires the supplemental benchmark in Consequences.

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
8. **Model choice is evidence-based and re-qualified on change.** An evaluation
   harness under `backend/scripts/content/qualification/` compares output with
   human captions (local precision/recall within ±3 s, per-language error rates,
   clip failure rate) using cached references. A model or prompt change requires a
   new harness run before it is configured anywhere.

## Consequences

- Development evidence, 2026-10-10, five videos (English 1, Chinese 2, Japanese 2,
  human captions as reference), 60 s clips, local F1 within ±3 s:
  `gemini-3.6-flash` (requested as `gemini-3.5-flash`) 90.0% and 90.1% on two
  runs; `gemini-3.8-flash` 90.4% and 85.3%; `gemini-3.1-flash-lite` 84.6% (one run,
  shutdown announced for 2027-05-07); `gemini-3.5-flash-lite` 60.0% and 63.3%.
  5 of 266 clips (1.9%) failed and would have needed a retry. Whole-video requests drifted by
  tens of seconds; clipping fixed timing. The sample is small and some reference
  captions are abridged; this is direction, not qualification.
- Proposed default `gemini-3.8-flash` (latest stable Flash), with `gemini-3.6-flash`
  as the evaluated alternative. Acceptance requires a supplemental run: at least
  three `gemini-3.8-flash` runs and one `gemini-3.1-pro-preview` run on at least
  ten videos covering the supported target languages, recording `modelVersion`.
- Accuracy is roughly 90%, not caption-exact: fillers, spelling variants,
  kanji/kana choices and clip-boundary words differ, and errors propagate into
  Concepts and LearningObjects. Clients should label AI transcripts as such; that
  is a separate client task.
- Cost at 2026-10-10 promotional prices is about $0.007 per video minute for
  `gemini-3.8-flash` (doubling from 2027-01-01), within the free-tier 8 h/day while
  eligible. Free-tier data may be used by Google; inputs are public videos only.
  The YouTube URL feature is preview: limits and pricing can change.
- Each import makes about one request per video minute; long videos multiply cost
  and latency. A maximum supported duration must be set before release.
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
