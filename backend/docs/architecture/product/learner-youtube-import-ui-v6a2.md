# Learner YouTube import UI — V6A2

Status: implemented locally

Scope: Flutter V2 Library, import, processing, retry, and Video Detail shell

## 1. Flutter feature architecture

The production implementation lives under `deeplingo_app/lib/features/library`
and follows the existing four-layer feature structure:

```text
domain       typed learner-safe models and LibraryRepository
data         ApiLibraryRepository using the shared authenticated ApiClient
application  LibraryBloc and VideoDetailCubit
presentation Library screen, import sheet, cards, and detail shell
```

No code or dependency is imported from `mobile_app`.

## 2. Models and API boundary

Flutter models only the learner-safe 6A-1 fields. It does not model provider
payloads, processing traces, service-role metadata, Concepts, LearningObjects,
or raw transcript records.

`VideoProcessingStatus` represents `pending`, `processing`, `ready`, `failed`,
and a defensive `unknown` state. Unknown future values never become ready and
are neither polled nor navigable.

`ApiLibraryRepository` uses the shared `ApiClient` and its Supabase JWT/session
behavior. Import serializes exactly:

```json
{"url": "<learner pasted URL>"}
```

Routes:

```text
POST /learner/me/library/videos
GET  /learner/me/library/videos
GET  /learner/me/library/videos/{library_item_id}
POST /learner/me/library/videos/{library_item_id}/retry
```

Malformed DTOs become the existing product-safe `UnknownFailure`; they do not
crash widgets or expose response diagnostics.

## 3. LibraryBloc ownership

`LibraryBloc` owns initial load, manual refresh, import, duplicate-safe upsert,
per-item status refresh, and retry. It does not own playback, transcripts,
Concept interaction, learning sessions, or review.

The server-returned `library_item_id` is the identity used to insert or update
an item. Repeated imports therefore update one card rather than fabricating or
duplicating local content.

## 4. Polling lifecycle

Polling uses a centralized four-second interval and detail requests for only
items in `pending` or `processing`.

The Bloc uses one cancellable, one-shot timer:

```text
active item exists
→ schedule one timer
→ refresh active details
→ reconcile returned items
→ schedule the next timer only if an item remains active
```

This prevents overlapping or duplicate periodic loops. Polling stops for
`ready`, `failed`, and `unknown`, and the timer is cancelled when the Bloc is
closed. Re-entering the Library creates a new Bloc and reloads authoritative
server state. Pull-to-refresh performs the same authoritative list reload.

## 5. Screen states

The Library screen supports:

- design-system skeletons during initial load;
- a product empty state and Add Video CTA;
- a bottom-sheet URL form with lightweight HTTP URL validation;
- a non-blocking import banner;
- pending and processing cards without fabricated percentages;
- safe failed cards and retry only when `failure.retryable` is true;
- ready cards that navigate to detail;
- manual pull-to-refresh and safe action-error banners.

Thumbnail failures use a local visual fallback. Duration is formatted only from
the backend value.

## 6. Navigation and Video Detail

The former Library placeholder is replaced by `LibraryScreen`. Ready cards
navigate with the learner association identity:

```text
/library/videos/{library_item_id}
```

`VideoDetailCubit` always reloads detail through `LibraryRepository`; it does
not trust the card object as authoritative. The 6A-2 shell presents thumbnail,
title, description, language, duration, processing state, and transcript
availability. It intentionally contains no player or transcript interaction.

## 7. Error and authentication behavior

The feature reuses `ApiClient`, `SessionManager`, and the existing global 401
session invalidation boundary. HTTP/provider details are not rendered. Failed
content maps stable failure codes to local product copy; unknown failure codes
use a generic safe message.

## 8. Hosted E2E status

```text
HOSTED IMPORT E2E: BLOCKED ON MIGRATION
```

The 6A-1 migration has not been applied because this checkout has no linked,
project-ref-guarded development Supabase target. No hosted import or production
mutation was attempted.

## 9. 6A-3 handoff

6A-3 can extend the ID-loaded Video Detail route with a production player and
the richer transcript aggregate. LibraryBloc should remain focused on Library
membership and processing lifecycle; player, transcript, and Concept state
belong to their own feature/application boundaries.
