# ADR-006 — Assessment / Learner / Review Separation

## Status

Accepted architectural direction in 6B-0 (2026-09-27).
Current behavior and migration gaps remain in [the audit](../AUDIT_6B0.md).
No production migration is executed by accepting this decision.

## Context

MasteryEvidenceService currently spans judgment, learning projections and scheduling; the atomic RPC already commits their effects together.

## Decision

Assessment owns Attempts, judgments, Evidence acceptance and application coordination. Learner owns mastery/skill target policies. Review owns scheduling/provenance/FSRS proposals. Keep distinct models/owners while committing approved effects in one atomic persistence boundary.

## Consequences

One application marker per authoritative Assessment remains required. Separation is not permission to asynchronously deliver each state effect. Consumer-owned ports avoid implementation cycles without duplicating the subsystem.

