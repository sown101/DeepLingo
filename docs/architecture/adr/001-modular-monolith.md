# ADR-001 — Modular Monolith

## Status

Accepted architectural direction in 6B-0 (2026-09-27).
Implemented in the backend module structure ([ADR-015](015-backend-module-structure.md));
remaining gaps are in the [debt register](../DEBT_REGISTER.md).

## Context

The V3 loop shares PostgreSQL and requires atomic learner effects; API and worker processes already separate workload execution.

## Decision

Keep one modular monolith with identity/content/learning/assessment/learner/review ownership. Scale processes, queries and queues before service extraction. Library remains content-owned.

## Consequences

No microservices or Neo4j introduction. Package isolation is gradual; existing horizontal packages remain migration debt. Extraction needs measured criteria and a new accepted ADR.

