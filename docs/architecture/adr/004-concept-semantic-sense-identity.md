# ADR-004 — Concept Semantic Sense Identity

## Status

Accepted architectural direction in 6B-0 (2026-09-27).
Implemented in the backend module structure ([ADR-015](015-backend-module-structure.md));
remaining gaps are in the [debt register](../DEBT_REGISTER.md).

## Context

A pre-5L-4 surface-only key could merge unrelated senses; the current resolver/migration includes sense_key.

## Decision

Concept is a semantic sense with current uniqueness (language_code, type, normalized_text, sense_key). DictionaryEntry remains linguistic reference and is connected through explicit links. Validate proposed sense identity through trusted resolution.

## Consequences

Preserve stable Concept IDs, mastery and review histories. Do not reintroduce normalized-surface identity. Legacy UUID-backed sense keys remain explicit curation/provenance debt, not automatic proof of semantic completeness.

