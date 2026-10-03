# ADR-001 — Modular Monolith

## Status

Accepted architectural direction in 6B-0 (2026-09-27).
Current behavior and migration gaps remain in [the audit](../AUDIT_6B0.md).
No production migration is executed by accepting this decision.

## Context

The V3 loop shares PostgreSQL and requires atomic learner effects; API and worker processes already separate workload execution.

## Decision

Keep one modular monolith with identity/content/learning/assessment/learner/review ownership. Scale processes, queries and queues before service extraction. Library remains content-owned.

## Consequences

No microservices or Neo4j introduction. Package isolation is gradual; existing horizontal packages remain migration debt. Extraction needs measured criteria and a new accepted ADR.

