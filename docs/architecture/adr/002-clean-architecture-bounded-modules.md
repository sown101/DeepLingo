# ADR-002 — Clean Architecture Inside Bounded Modules

## Status

Accepted architectural direction in 6B-0 (2026-09-27).
Current behavior and migration gaps remain in [the audit](../AUDIT_6B0.md).
No production migration is executed by accepting this decision.

## Context

Business ownership is present, but global domain/services import concrete repositories/settings/frameworks and mixed models.

## Decision

Organize target code by bounded business module first. Inside each, API calls application/domain and infrastructure implements consumer-owned ports. Bootstrap injects concrete adapters/configuration. Domain has no transport/vendor/environment dependencies.

## Consequences

6B-0 does not move packages. Existing violations are recorded. Use vertical migrations and narrow compatibility bridges rather than a global horizontal rewrite or shared-kernel dumping ground.

