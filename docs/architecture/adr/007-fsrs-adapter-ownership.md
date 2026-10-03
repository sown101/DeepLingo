# ADR-007 — FSRS Adapter Ownership

## Status

Accepted architectural direction in 6B-0 (2026-09-27).
Current behavior and migration gaps remain in [the audit](../AUDIT_6B0.md).
No production migration is executed by accepting this decision.

## Context

Canonical V3 schedules through FSRSAdapter, currently under domain; legacy vocabulary calls the vendor directly.

## Decision

All canonical scheduling math stays in review-owned FSRSAdapter behind a vendor-neutral scheduling contract. Treat the SDK-facing adapter as infrastructure. Server policy maps accepted Evidence to ReviewGrade; PostgreSQL persists the target.

## Consequences

No client/provider/SQL formulas or direct new SDK use. Move the existing adapter without changing parameters/results in 6B-1B. Legacy direct FSRS is an explicit violation to isolate/remediate, not a sanctioned exception.

