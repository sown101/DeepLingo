# DeepLingo Backend Foundation v4A

Round 4A establishes a secure FastAPI foundation for PostgreSQL v3. It does not migrate the legacy feature endpoints, does not modify mobile code, and does not perform database migrations or destructive database operations.

## Current Backend Architecture

- Entrypoint: `app/main.py`.
- Routers: legacy feature routers for videos, subtitles, library, vocabulary, channels, shadowing, and dictionary are registered under `/api/v1`.
- Configuration: `app/core/config.py` loads environment variables from `.env` with `pydantic-settings`.
- Supabase access: `app/db/supabase.py` creates a singleton Supabase client with `SUPABASE_URL` and `SUPABASE_KEY`.
- Neo4j access: `app/db/neo4j.py` owns the singleton Neo4j connection and is still used by health checks and legacy code.
- Background work: `app/workers/video_processor.py` performs direct legacy Supabase table operations for video/subtitle processing.
- Existing tests: no committed test suite was present before this round; an empty `backend/test` directory existed.

## Problems Discovered

- Legacy library and vocabulary routes trust `user_id` query parameters.
- `app/features/library/router.py` still contains a fallback user id (`test-user-123`) for legacy compatibility.
- Several legacy routers, services, repositories, and workers access Supabase tables directly.
- Existing legacy Supabase access targets unqualified public tables such as `videos`, `subtitles`, `channels`, `saved_words`, and `word_groups`.
- `app/import_cedict.py` can print partial Supabase key material and intentionally prefers service-role-style environment variables for an import script. Do not run this script in shared logs without redaction.
- `backend/.env` exists locally and contains secret-like configuration names. It is ignored by `D:\DeepLingo\.gitignore` and is not tracked by Git.
- Mobile references `SUPABASE_KEY` as an anon/publishable client key; no service-role mobile exposure was found by source scan.

## New Authentication Flow

Mobile/client requests send a Supabase Auth access token in:

`Authorization: Bearer <jwt>`

FastAPI resolves identity through `app/api/dependencies/auth.py`:

1. Require Bearer authentication.
2. Reject missing, malformed, expired, invalid, or disallowed tokens with `401`.
3. Validate JWT signatures through `app/core/security.py`.
4. Return a typed `CurrentUser`.

Authentication identity comes from Supabase JWT, not client-supplied `user_id`.

## JWT Verification

Supabase documentation checked during this round:

- `https://supabase.com/docs/guides/auth/jwts`
- `https://supabase.com/docs/guides/auth/oauth-server/oauth-flows`
- `https://supabase.com/docs/guides/auth/signing-keys`

Supabase documents asymmetric signing keys and the JWKS endpoint:

`<SUPABASE_URL>/auth/v1/.well-known/jwks.json`

The backend now supports these modes:

- `SUPABASE_JWT_VERIFICATION_MODE=jwks`: preferred mode; verifies RS256/ES256 signatures using Supabase JWKS, issuer, audience, and expiry.
- `SUPABASE_JWT_VERIFICATION_MODE=auth-server`: fallback for legacy HS256 projects without public JWKS; verifies by calling Supabase Auth `/auth/v1/user` using the configured backend key.
- `SUPABASE_JWT_VERIFICATION_MODE=hs256`: explicit local/test mode requiring `SUPABASE_JWT_SECRET`; not recommended for production.

User-facing request authentication rejects `service_role` bearer tokens. Service-role keys must remain server-side and are not accepted as user identity.

## CurrentUser Model

`CurrentUser` is intentionally small:

- `id: UUID`
- `role: str`
- `email: str | None`
- internal raw claims excluded from API serialization

It represents only authenticated identity. Profile data, language preferences, subscriptions, mastery, and learning state remain domain data.

## Authorization Model

Reusable authorization helpers now live in `app/api/dependencies/auth.py`:

- `require_authenticated_user`
- `assert_user_owns_resource`
- `reject_mismatched_user_id`

Compatibility endpoints may temporarily accept `user_id`, but `user_id` is only accepted when it equals `current_user.id`. A mismatch returns `403`.

## Repository Boundary

New repositories live under `app/repositories/v3` and depend on injected Supabase clients. New v3 code follows:

Router -> Domain Service -> v3 Repository -> PostgreSQL v3

Routers should not query v3 tables directly. Repositories map rows into typed domain models from `app/domain/models/v3.py`.

## v3 Schema Boundary

Every v3 repository uses schema `v3` explicitly through the Supabase client schema boundary, and exposes a `qualified_table_name` such as `v3.languages` for tests and auditability. This prevents accidental reads from legacy public tables.

## Supported v3 Tables

Round 4A adds repository classes for:

- `v3.profiles`
- `v3.languages`
- `v3.user_language_preferences`
- `v3.channels`
- `v3.videos`
- `v3.video_transcripts`
- `v3.transcript_segments`

Later rounds should add dictionary, concept, learning object, mastery, session, attempt, assessment, and review repositories when their services are implemented.

## Public vs User-Owned vs Server-Controlled

Public/reference-like:

- `languages`
- `channels`
- `videos`
- `video_transcripts`
- `transcript_segments`

User-owned:

- `profiles`
- `user_language_preferences`
- future learner state, mastery, sessions, attempts, review state, saved concepts, and word groups

Server-controlled ingestion/domain content:

- transcript mutation paths
- translations and romanizations
- dictionary/concept/learning-object extraction outputs
- assessments and review events where controlled by trusted backend workflows

## Service-Role Separation

User-facing auth uses only Supabase Auth access tokens. Service-role credentials are not used to determine request identity. Server-side privileged operations should remain isolated behind explicit ingestion/admin repositories and should never be returned to clients or placed in mobile/frontend configuration.

## API Proof Points

New foundation router mounted at `/api/v1/v3`:

- `GET /api/v1/v3/languages`: public/reference read path.
- `GET /api/v1/v3/me`: protected current-user resolution.
- `GET /api/v1/v3/profile`: protected profile lookup scoped to `current_user.id`.
- `GET /api/v1/v3/language-preferences`: protected user-owned lookup scoped to `current_user.id`; optional compatibility `user_id` mismatches return `403`.

## Legacy Compatibility Strategy

Legacy endpoints remain registered and unchanged. Future rounds can add adapters that translate legacy route contracts into v3 domain service calls:

Legacy API -> Legacy Adapter -> v3 Domain Service -> v3 Repository

v3 services and repositories must not depend on legacy public table names.

## Testing Strategy

Tests added under `backend/test` cover:

- missing auth -> `401`
- malformed bearer token -> `401`
- invalid token -> `401`
- expired token -> authentication failure
- signed valid token -> typed `CurrentUser`
- invalid token signature -> authentication failure
- raw claims/service-role material not serialized from `/me`
- User A cannot request User B's user-owned preferences
- User A can request User A's preferences
- public language data remains public
- protected profile data requires authentication
- service-role bearer token is rejected for user auth
- repositories target `v3`
- repositories map rows into typed models
- user-scoped repository methods add `user_id = current_user.id` filters

The tests use mocked JWT verification, local HS256 test tokens, dependency overrides, and fake repository clients. They do not create fake users in the production Supabase database.

## Validation Results

- `venv\Scripts\python.exe -m pytest -q`: 13 passed.
- `venv\Scripts\python.exe -m compileall app -q`: passed.
- FastAPI `TestClient` root request returned `200`.

Warnings observed:

- Existing Pydantic v2 deprecations from class-based `Config`.
- Existing FastAPI `on_event` deprecations.
- Supabase package warning about deprecated `gotrue`.
- Global system Python can import the local `backend/supabase` directory as a namespace instead of the installed Supabase package. The project venv resolves Supabase correctly.

## Known Limitations

- Legacy endpoints still trust query-string `user_id`; this round intentionally did not migrate all existing routes.
- v3 write paths for ingestion/content are not implemented.
- Profile auto-provisioning is not implemented; missing `v3.profiles` rows return `404`.
- No live Supabase integration tests were run because this round avoids creating test users/data in production.
- No database migration was required or applied.

## Next-Round Boundary

The backend is ready for:

Round 4B - Content / Transcript Ingestion Migration

Round 4B should migrate server-controlled channel/video/transcript ingestion flows into v3 repositories without adding learning-object extraction, session planning, mastery updates, FSRS, gamification, or mobile migration.
