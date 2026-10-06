# ADR-007 — FSRS Adapter Ownership

## Status

Accepted architectural direction in 6B-0 (2026-09-27).
Implemented in the backend module structure ([ADR-015](015-backend-module-structure.md));
remaining gaps are in the [debt register](../DEBT_REGISTER.md).

## Context

At decision time FSRSAdapter lived under domain and legacy vocabulary called the vendor directly.

Implementation: the legacy path was removed (6B-1B) and FSRSAdapter is `modules/review/infrastructure/fsrs_adapter.py` behind the `SchedulingAlgorithm` port (ADR-015).

## Decision

All canonical scheduling math stays in review-owned FSRSAdapter behind a vendor-neutral scheduling contract. Treat the SDK-facing adapter as infrastructure. Server policy maps accepted Evidence to ReviewGrade; PostgreSQL persists the target.

## Consequences

No client/provider/SQL formulas or direct new SDK use. Legacy direct FSRS is an explicit violation to isolate/remediate, not a sanctioned exception.

