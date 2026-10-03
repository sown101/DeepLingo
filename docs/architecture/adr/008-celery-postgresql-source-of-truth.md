# ADR-008 — Async Processing via Celery with PostgreSQL Source of Truth

## Status

Accepted architectural direction in 6B-0 (2026-09-27).
Current behavior and migration gaps remain in [the audit](../AUDIT_6B0.md).
No production migration is executed by accepting this decision.

## Context

Global video/transcript preparation is dispatched through Celery/Redis; claims/readiness are persisted in PostgreSQL and task results are not consumed as product state.

## Decision

Keep Celery/Redis as processing transport and PostgreSQL as durable product truth. Content owns job intent/use cases; infrastructure owns broker/worker adapters. Preserve conditional claims and stable content IDs.

## Consequences

Separate workers do not imply microservices or inter-module event sourcing. Current publish gap, missing leases and stranded processing are real 6B-2 debt. This ADR does not claim transactional delivery or exactly-once processing.

