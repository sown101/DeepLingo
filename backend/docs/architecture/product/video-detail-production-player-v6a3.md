# 6A-3 — Video Detail + Production Player

Date: 2026-09-22. Active implementation: `backend/` and `deeplingo_app/`.
`mobile_app/` is read-only reference and was not changed in this round.

## Architecture and navigation

Ready Library item → authoritative Video Detail → Watch → dedicated player route
`/library/videos/:libraryItemId/watch` → Back → preserved Video Detail.
The player is outside the tab shell. It cannot silently continue through tab changes.
Auth/onboarding router guards and the shared JWT-injecting ApiClient remain in force.

`features/video/` owns the complete flow:

- domain: PlayableVideo, TranscriptSegmentView, VideoTranscript, VideoRepository,
  and the pure SegmentResolver.
- data: ApiVideoRepository and YouTubeVideoController.
- application: VideoCubit, VideoState, VideoMediaController/VideoMediaSnapshot.
- presentation: VideoPlayerScreen/VideoPlayerView.

One route-scoped Cubit owns one media controller. LibraryBloc and ReviewBloc do
not own playback. The existing `youtube_player_iframe` 6.0.2 dependency is reused.
Unlike DICTATION, this controller has no bounded source window, forced initial
offset, replay-window semantics or end-of-window auto-stop.

## Minimal learner-safe backend contracts

Two independently recoverable reads under `/api/v1/v3`:

- `GET /learner/me/library/videos/{library_item_id}/playback`
- `GET /learner/me/library/videos/{library_item_id}/transcript`

Both verify authenticated `CurrentUser.id` owns the exact Library association
before reading global content. Missing/cross-user associations return the same
404; non-ready content returns 409. Unsupported media returns safe 422. Missing,
empty, duplicate or malformed transcript data returns recoverable 409; unexpected
repository faults return generic 503. Raw exception details are not returned.

Playback DTO: `library_item_id`, `video_id`, `provider=youtube`, validated
11-character `external_video_id`, `title`, `language_code`, nullable `duration_ms`.
Only explicit learner-safe fields are projected; DTO extra fields are forbidden.

Transcript DTO:

```text
library_item_id
language_code
translation_language_code (nullable)
segments[]
  segment_id
  sequence
  text
  start_ms
  end_ms
  translation: {language_code, text} | null
  romanizations: [{system, text}]
```

Choose the original track matching the video's original language, preferring
caption_track, then stable track UUID order. Sort segments by start_ms, sequence.
Translations are selected using the authenticated learner's support-language
preference, never a client-supplied authority field. Only active romanization
systems are returned, in stable code order. The UI displays the first available
system; system-selection preferences are future work.

The repository joins translations and romanizations server-side, with 500-row
pages and a strict supported size below 10,000 segments. It rejects oversized
transcripts instead of returning silently truncated timing. There is one mobile
transcript request, not N requests per segment. No schema changes were necessary
for these new read endpoints.

No Concept, LearningObject, provider metadata, generation diagnostics, assessment
authority, secret keys or raw persistence models are exposed.

## Trusted timing

Only persisted backend `start_ms`/`end_ms` determine subtitle timing. Interval
semantics are `start_ms <= position < end_ms`; there is no arbitrary timing offset.

- Before first, between segments, and at/after the final end: no active segment.
- Overlap: latest start wins; equal starts use highest sequence. A shorter
  overlapping segment can finish and reveal the still-active earlier segment.
  A complete tie uses stable earlier list index.
- Zero/negative duration, negative starts, empty text and duplicate identity are
  rejected during decoding. The pure resolver additionally ignores invalid
  timing on directly constructed test models.
- Sweep-line preprocessing uses an ordered active set, O(N log N), and records
  non-overlapping boundary intervals. Each media tick/seek uses binary search,
  O(log N), with no full transcript scan.

Player events are sampled at 250 ms. Tapping a row sends its exact persisted
start to media seek. The active row changes only on the subsequent real position
event, not optimistically from the tap. Player duration comes from media events.

## Transcript UX

The transcript is an indexed, lazily built list (`scrollable_positioned_list`
0.3.8), supporting variable-height multilingual rows and distant seeks.
Only active-index changes issue follow scroll commands. A learner drag suspends
follow until the explicit Follow action; there is no timer that fights scrolling.
Highlight applies to the entire active segment only, never inferred word spans.

Original text is always visible. Translation defaults on where supplied;
romanization defaults off. Controls appear only if usable backend text exists.
There is no client translation or romanization generation. Toggles are scoped to
the current screen session and do not create a preference/progress subsystem.

Legacy ruby attempted character/reading alignment heuristically. The canonical
data has only segment readings, not trusted token alignment. True ruby/furigana
is therefore deferred; readings are secondary segment text, never fake ruby.

## Lifecycle and safe failures

Metadata, transcript and player readiness load independently. The player cues,
not autoplays, on entry. Native YouTube controls provide play/pause/seek. Metadata
and media errors offer Retry video; transcript failure offers separate retry and
does not prevent watching. Missing content does not create an empty blank screen.

Initialization has a 25-second deadline, media commands a five-second deadline;
the shared ApiClient has bounded network timeouts. A load generation guards late
responses and route disposal. Listeners/subscriptions and initialization timer
are removed on close. Closing pauses media before controller disposal.

Any non-resumed app lifecycle state pauses playback. Foreground return never
automatically resumes it. Leaving the screen pauses immediately and closes the
controller. Temporary same-route UI retains the owner/position. Persistent
continue watching is DEFERRED: no current V3 progress contract was found.

Inline landscape remains usable without resetting route state. The fullscreen
button and vertical fullscreen gesture are disabled in V1; polished fullscreen
landscape integration is explicit debt, not an unverified claim.

## Legacy lessons (reference only)

Read the legacy video-player screen and ruby widget to compare position tracking,
scrolling, seeking and language controls. Retained the interaction intent only.
Replaced its linear scan, inclusive end boundary, arbitrary timing tolerance and
heuristic ruby alignment. No legacy auth, API client, repository, state manager,
navigation or visual component was copied. The existing unrelated dirty
`mobile_app/lib/core/constants/api_constants.dart` retained its baseline SHA256:
`329CFCFF37C9709694E499EC3ADCC0CA975C8A124CBB2C44793A8F1F56B05725`.

## Hosted development verification

Management access became available. Verified the exact previously authorized
development target against local `ENVIRONMENT=development`, configured URL and
the 5L-4 project record before applying the existing 6A-1 migration through the
Supabase management API. No production project was touched.

Applied `20260922044507_v6a1_content_library_contracts.sql` unchanged. Follow-up
checks: learner_videos exists, RLS enabled, authenticated SELECT uses auth.uid()
ownership, anon SELECT denied, authenticated INSERT denied, service writes
granted. This is a deployment of existing 6A-1, not a new 6A-3 schema migration.

`scripts/smoke_video_player.py` uses the existing explicit seeding/project guards,
requires development, keeps disposable credentials outside the repository, and
never prints credentials. Real Supabase users/JWTs exercised local production
FastAPI routes against hosted persistence. Results:

- Public `jNQXAC9IVRw` metadata and captions fetched through existing ingestion.
- Two original English segments persisted; no aligned translation or romanization
  was available. Those toggles correctly do not appear for this sample.
- Two learners imported the same global video with distinct Library memberships.
- Repeat import reused the same membership.
- Unauthenticated playback/transcript denied (401); cross-user denied (404).
- Direct own-row read succeeds, cross-row read empty, direct insert denied by
  hosted grants/RLS. Real safe aggregate reads pass.

The real public video/captions are retained as shared development content;
cleanup targets only the known smoke learners and associations, and revokes
their sessions. Final guarded cleanup returned `status=clean`,
`users_removed=2`, `shared_video_retained=true`; the disposable auth users and
their Library associations were removed. No unrelated hosted rows were deleted.

5L-4 remains pending: hosted `v3.concepts.sense_key` is absent. It does not block
playback but remains a gate for trusted Concept interaction in 6A-5.

Supabase security adviser reports existing unrelated warnings: pg_trgm in public,
public.mv_video_stats selectable via Data API, leaked-password protection off.
They were not silently changed in this player round. See remediation links:
[extension placement](https://supabase.com/docs/guides/database/database-linter?lint=0014_extension_in_public),
[materialized views](https://supabase.com/docs/guides/database/database-linter?lint=0016_materialized_view_in_api),
[password protection](https://supabase.com/docs/guides/auth/password-security#password-strength-and-leaked-password-protection).

## Automated verification

- Backend: 978 passed, 6 skipped (16 new player tests); compileall and pip check pass.
- Flutter: 151 passed (36 new focused tests); analyzer clean; pub get passes;
  normal-entry `flutter build apk --debug` passes.
- Resolver boundary/gap/overlap/arbitrary-seek tests pass after ordered-set change.
- Widget coverage includes active style, seek, support-text toggles, independent
  errors/loading, manual-scroll suspension/follow, lifecycle and landscape at
  1.5x text scale. Fake media is confined to tests, not production playback.
- No semantic schema, confidence threshold, leakage check or adaptive engine
  behavior changed.

## Android and visual verification

The pre-existing emulator had insufficient storage for the integration APK.
No unrelated apps/data were deleted. An isolated temporary AVD was created from
the installed system image for `integration_test/video_player_smoke_test.dart`.
`emulator-5556` booted with network access and installed Google WebView 134.
The normal Flutter binding through a development-only entrypoint, using a
disposable learner session, showed
Library → ready “Me at the zoo” → Video Detail → Watch → loaded YouTube media.
The iframe played the real hosted `jNQXAC9IVRw` sample from 0:01 to 0:19.
Active highlighting moved from the first persisted interval
`[1200, 7974)` ms to the second `[7974, 18881)` ms as media time advanced.

Native Android row taps (not WidgetTester-synthesized taps) also drove the
player. In a controlled jump, the first row restarted playback near 0:01;
two seconds later tapping the second row produced a 0:09/0:19 player position
and second-row highlight. Natural playback could not have reached 0:09 in that
window. Backgrounding during confirmed playback at 0:09 and returning three
seconds later showed the same single player paused at 0:11; it did not resume
automatically. Navigating back disposes the route/controller in automated tests.

Evidence outside the repository:

- `C:\Users\Lenovo\.codex\visualizations\2026\09\15\01a0a36d-bf68-7633-8cf6-c2cf0b36730b\video-v6a3-library.png`
- `C:\Users\Lenovo\.codex\visualizations\2026\09\15\01a0a36d-bf68-7633-8cf6-c2cf0b36730b\video-v6a3-detail.png`
- `C:\Users\Lenovo\.codex\visualizations\2026\09\15\01a0a36d-bf68-7633-8cf6-c2cf0b36730b\video-v6a3-replay.png` (first segment, 0:01)
- `C:\Users\Lenovo\.codex\visualizations\2026\09\15\01a0a36d-bf68-7633-8cf6-c2cf0b36730b\video-v6a3-jump-proof.png` (second segment, 0:09 after native seek)
- `C:\Users\Lenovo\.codex\visualizations\2026\09\15\01a0a36d-bf68-7633-8cf6-c2cf0b36730b\video-v6a3-bg-before.png` and `video-v6a3-bg-after.png` (0:09 playing → 0:11 paused)

The cleaned `integration_test/video_player_smoke_test.dart` passed on the
emulator with `--disable-dds`: authenticated navigation, hosted transcript,
real YouTube time, both active segments, seek then resume, route disposal and
sign-out. Flutter's integration-test binding intercepts physical device taps,
so its controller-level seek assertion is supplemented by the normal-app native
tap evidence above. `integration_test/manual_video_smoke.dart` is retained
intentionally as a development-only normal binding for repeatable native touch
and lifecycle checks; it must never be shipped as an app entrypoint. All its
disposable credentials were revoked and removed by guarded cleanup; the
temporary state and Dart-defines files were removed as well.

One narrow YouTube iframe behavior remains: when a row is tapped while the
video is paused, `seekTo` succeeds but the iframe does not publish its new
position/currentTime until playback resumes. The transcript therefore keeps
the old highlight while paused, then reconciles to actual time on resume.
We verified this with a failing paused-only integration assertion and a passing
seek-then-play assertion. A speculative adapter change querying `currentTime`
immediately after `seekTo` did not help and was reverted. Do not infer a target
highlight from the tap; investigate a player-confirmed paused seek in 6A-4.
This does not affect the proven active-playback seek path.

The two-segment sample keeps both rows visible, so physical auto-scroll motion
and manual drag → Follow resumption were not observable on this hosted fixture;
controlled widget tests pass. Hosted translation and romanization are absent;
their presentation tests pass with controlled fixtures. Inline English text was
legible with clear active highlighting and retry UI. Fullscreen landscape polish
and a longer multilingual hosted fixture remain visual/runtime debt.

Final regressions on the unchanged production player: `flutter pub get`,
`flutter analyze` (no issues), `flutter test` (151 passed), and standard-entry
`flutter build apk --debug` all pass. Backend regression remains 978 passed,
6 skipped; no backend code was changed during this resumed runtime check.

## 6A-4 handoff / deliberately deferred

Build Interactive Transcript Foundation on this trusted relationship:
real media time → authoritative transcript segment. Keep segment identity and
timing separate from later trusted Concept/LO occurrence resolution.

Deferred: Concept popups, client substring matching, LO highlighting/spans,
practice/session CTAs, speech/pronunciation/shadowing, persisted continue watching,
token ruby alignment, romanization-system selection, fullscreen polish, transcript
pagination/streaming beyond the explicit size bound.

Official package references:
[YouTube player](https://pub.dev/packages/youtube_player_iframe),
[indexed transcript list](https://pub.dev/packages/scrollable_positioned_list).
