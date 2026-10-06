# ADR-008 — Async Processing via Celery with PostgreSQL Source of Truth

## Status

Accepted architectural direction in 6B-0 (2026-09-27).
Implemented in the backend module structure ([ADR-015](015-backend-module-structure.md));
remaining gaps are in the [debt register](../DEBT_REGISTER.md).

## Context

Global video/transcript preparation is dispatched through Celery/Redis; claims/readiness are persisted in PostgreSQL and task results are not consumed as product state.

## Decision

Keep Celery/Redis as processing transport and PostgreSQL as durable product truth. Content owns job intent/use cases; infrastructure owns broker/worker adapters. Preserve conditional claims and stable content IDs.

## Consequences

Separate workers do not imply microservices or inter-module event sourcing. This ADR does not claim transactional delivery or exactly-once processing. The publish gap, leases and stranded-processing recovery were later addressed by [ADR-010](010-durable-content-work-delivery.md)–[ADR-013](013-linux-prefork-worker-execution-topology.md).

