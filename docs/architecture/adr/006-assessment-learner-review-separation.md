# ADR-006 — Assessment / Learner / Review Separation

## Status

Accepted architectural direction in 6B-0 (2026-09-27).
Implemented in the backend module structure ([ADR-015](015-backend-module-structure.md));
remaining gaps are in the [debt register](../DEBT_REGISTER.md).

## Context

At decision time MasteryEvidenceService spanned judgment, learning projections and scheduling; the atomic RPC already committed their effects together.

Implementation (ADR-015): learner owns mastery/skill target computation as pure functions, review exposes scheduling through a port, and assessment coordinates the single atomic application RPC.

## Decision

Assessment owns Attempts, judgments, Evidence acceptance and application coordination. Learner owns mastery/skill target policies. Review owns scheduling/provenance/FSRS proposals. Keep distinct models/owners while committing approved effects in one atomic persistence boundary.

## Consequences

One application marker per authoritative Assessment remains required. Separation is not permission to asynchronously deliver each state effect. Consumer-owned ports avoid implementation cycles without duplicating the subsystem.

