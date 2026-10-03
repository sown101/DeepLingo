# ADR-003 — Server-Owned Learner Authority

## Status

Accepted architectural direction in 6B-0 (2026-09-27).
Current behavior and migration gaps remain in [the audit](../AUDIT_6B0.md).
No production migration is executed by accepting this decision.

## Context

V3 verifies Supabase identity and derives learner state from trusted activity/context and accepted Evidence; older routes still violate this boundary.

## Decision

Clients supply learner interaction and validated preference requests. Server resolves identity, ownership, execution language, activity/Concept/occurrence, grading, Evidence, learner state, review/FSRS, completion and provider selection.

## Consequences

RLS does not replace service-role ownership checks. Legacy caller-user-id/ratings and old Attempt upsert must be isolated/remediated; no new code may copy them. Learner-safe DTOs exclude hidden grading data.

