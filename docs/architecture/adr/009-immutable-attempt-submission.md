# ADR-009 — Immutable Attempt Submission and Reconciliation

## Status

Accepted design by the explicit 6B-1C project-owner task, 2026-09-27.
Updated 2026-09-28: the owner authorized the exact migration only on hosted development sqlcckgdfxyrepqawahn. Migration, real PostgreSQL concurrency and Android native-plugin/process-death reconciliation passed. A02 and Android 6A-8 are CLOSED. [6B-1C-R](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/react-browser-restart-v6b1cr.md) then passed real React same-profile browser-process restart/reconciliation and closed A10 on development. This is not other-environment DDL authorization or release certification. See [dated 6B-1C evidence](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/immutable-attempt-reconciliation-v6b1c.md).

## Context

Two debts shared one input boundary: numbered upsert could mutate a response after grading (A02), while append-only creation had no durable transport identity after a lost receipt (A10/6A-8). Neither an in-memory UI lock nor a payload hash distinguishes retry from a deliberate second answer.

## Decision

Require a client-generated UUID `submission_id` persisted on Attempt, unique per verified learner. Bind it immutably to the authoritative owned activity and raw JSONB response. Attempt's own UUID remains the receipt/Assessment foreign key. Keep `attempt_number` solely as server-allocated history metadata; preserve historical IDs/numbers/links.

The existing canonical POST is also the reconciliation operation: same learner/key/activity/raw response returns the original receipt; same learner/key with another target or response returns safe 409. No lookup endpoint, new receipt table, server-issued reservation or alternate subsystem. Changed timing/device metadata on retry is ignored; first observations never change.

A short service-only SECURITY INVOKER RPC checks ownership before key lookup, locks the activity, allocates history numbering and inserts or returns under a unique constraint. The immutable-row trigger rejects changed UPDATEs and unkeyed future INSERTs, including legacy rows. Empty search_path and revoked public/anon/authenticated execution preserve privileged write boundaries. Provider/FSRS work never occurs inside this transaction.

Flutter and React persist the original typed answer, UUID, resource/session selectors and optional Attempt receipt BEFORE POST. React's 6B-1C-R transport awaits a strict-durability IndexedDB transaction; pre-6B-1C-R localStorage is only same-principal migration input. Recovery fetches fresh safe execution, reconciles the original POST if receipt is unknown, then assesses that same receipt. Clear pending only after valid server feedback; clear/fence on logout/account changes. No persisted execution, hidden expected answer, score, Evidence, learner target or token belongs in this transport record.

## Alternatives

- Server-issued token: adds a reservation/delivery lifecycle without solving missing local persistence.
- One Attempt per execution/activity: suppresses legitimate deliberate submissions and conflates action with target.
- Payload hash: merges deliberate identical submissions and introduces normalization as identity.
- Dedicated idempotency table/lookup API: unnecessary extra state/atomic coordination; Attempt already stores canonical raw input.
- Client attempt_number/timestamp or memory-only locks: race-prone, mutable or lost at restart.

## Consequences

This is an explicitly authorized breaking transport correction: missing UUID is 422; the mutable numbered POST is removed (404), including its application/repository writer. There is no unsafe compatibility fallback. Apply the migration before deploying the new backend/clients together. DB failure/invalid receipt is safe 503, never a fabricated acknowledgement.

Historical rows keep NULL submission keys; they remain readable/assessable and become immutable when the trigger is deployed. No guessed backfill can recover a pre-upgrade lost unkeyed submission. Such legacy ambiguities require a verified existing receipt or explicit manual follow-up; do not synthesize a new key as if it were the old action.

JSONB object member order is irrelevant, text/array order is exact, and JSONB-equivalent numeric spellings compare equal; there is no assessment/text normalization. Identical retry retains original number/status/timestamps/metadata.

Assessment uniqueness, application uniqueness/CAS and atomic mastery/skills/ReviewState/Event effects remain distinct unchanged boundaries (ADR-006/007). A09 materialization CAS and provider-call exactly-once are not solved. Storage acknowledgement supports ordinary reload/restart recovery, not arbitrary disk loss, device power failure, app-data deletion or hostile local manipulation.

Source/unit/synthetic browser proof does not close A02/A10. Closure requires actual migrated PostgreSQL races and a committed response-loss recovery on a real client restart, including Android process-death verification for 6A-8.


## Live deployment note — 2026-09-28

Exact source 20260927145417 SQL maps to hosted management-API history version 20260927172542 by matching SQL MD5 and unchanged source SHA256. Do not blindly replay or repair migration history as part of another task. Empty historical tables were disclosed; future immutability, real concurrent receipts and unchanged graded relationships/effects were verified. Native Android DataStore survived actual process death; React hosted reload/account isolation passed. Separate whole-browser stop runs did not restore pending, with cause not established; A10 stays OPEN without changing the accepted contract to accommodate the failure.

The preceding paragraph is the historical 6B-1C checkpoint. The [6B-1C-R addendum](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/react-browser-restart-v6b1cr.md) isolated immediate localStorage write-back loss with a same-profile Chromium probe, corrected only React pending transport durability, and passed hosted same-profile whole-browser process-death recovery and account isolation. A10 is now CLOSED on development; backend/schema/accepted Attempt semantics are unchanged.
