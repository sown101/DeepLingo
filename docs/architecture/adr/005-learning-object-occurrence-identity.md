# ADR-005 — LearningObject Occurrence Identity

## Status

Accepted architectural direction in 6B-0 (2026-09-27).
Implemented in the backend module structure ([ADR-015](015-backend-module-structure.md));
remaining gaps are in the [debt register](../DEBT_REGISTER.md).

## Context

Content can contain repeated/overlapping expressions. Current exact-span migration validates text/video and preserves grounded identity.

## Decision

LearningObject is one concrete Concept occurrence, with stable ID, occurrence identity and authoritative half-open Unicode codepoint span/evidence in a trusted source segment. Original transcript is authoritative; rendering conversion is not resolution.

## Consequences

Do not infer taps by substring, move grounded occurrences or fabricate spans. Historical ambiguous null-span rows remain excluded from trusted interaction. Preserve exact-span constraints/triggers and source chain.

