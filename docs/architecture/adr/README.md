# Architecture decision records

New speculative tooling/services/modalities are not approved by these ADRs.

- [ADR-001 — Modular Monolith](001-modular-monolith.md)
- [ADR-002 — Clean Architecture Inside Bounded Modules (structure superseded by ADR-015)](002-clean-architecture-bounded-modules.md)
- [ADR-003 — Server-Owned Learner Authority](003-server-owned-learner-authority.md)
- [ADR-004 — Concept Semantic Sense Identity](004-concept-semantic-sense-identity.md)
- [ADR-005 — LearningObject Occurrence Identity](005-learning-object-occurrence-identity.md)
- [ADR-006 — Assessment / Learner / Review Separation](006-assessment-learner-review-separation.md)
- [ADR-007 — FSRS Adapter Ownership](007-fsrs-adapter-ownership.md)
- [ADR-008 — Async Processing via Celery with PostgreSQL Source of Truth](008-celery-postgresql-source-of-truth.md)

- [ADR-009 — Immutable Attempt Submission and Reconciliation](009-immutable-attempt-submission.md)
- [ADR-010 — Durable Content Work Delivery (region stage added 2026-10-19)](010-durable-content-work-delivery.md)
- [ADR-011 — Content Worker Lease and Fencing (accepted; development-qualified; region stage added 2026-10-19)](011-content-worker-lease-fencing.md)
- [ADR-012 — Bounded Content Retry and Admission Policy (accepted; scoped development; region stage added 2026-10-19)](012-bounded-content-retry-policy.md)
- [ADR-013 — Linux Prefork Worker Execution Topology (accepted; development-qualified)](013-linux-prefork-worker-execution-topology.md)
- [ADR-014 — Non-Evidential Speaking Practice: Shadowing and JAM (accepted for development)](014-speaking-practice.md)
- [ADR-015 — Backend Module Structure and Enforced Boundaries (accepted; supersedes ADR-002 structure)](015-backend-module-structure.md)
- [ADR-016 — Gemini YouTube-URL Transcription as a Content Transcript Source (accepted; English and Chinese, development)](016-gemini-youtube-transcription-source.md)
- [ADR-017 — Dictionary-Grounded Meanings (accepted; implemented for English and Chinese on development)](017-dictionary-grounded-meanings.md)
- [ADR-018 — Voice Companion with Learner Memory (accepted; phases 1–2 implemented on development)](018-voice-companion-conversation.md)
- [ADR-019 — Curriculum, Excerpt Index and Five-Minute Lessons (accepted; implementation deferred 2026-10-19)](019-curriculum-excerpt-index-lessons.md)
- [ADR-020 — Known Words, My Words and Example Sentences (accepted; phases 1 and 3 implemented on development)](020-known-and-saved-words.md)
- [ADR-021 — Bounded Companion Agent: Read-Only Tools, Study Plan and Proposals (accepted; G0 baseline and eval harness implemented on development; M1 S3 region context 2026-10-19)](021-bounded-companion-agent.md)
- [ADR-022 — Realtime Voice Companion (accepted for an owner-only trial; further steps deferred 2026-10-19)](022-realtime-voice-companion.md)
- [ADR-023 — Spoken Production Evidence (proposed; not accepted; deferred 2026-10-19)](023-spoken-production-evidence.md)

Deferred means not being implemented now; the decision stays in force. Current scope: [STATUS](../../product/STATUS.md).

Use Status, Context, Decision and Consequences.
A superseding decision needs explicit project-owner approval and linked history.
See [root governance](../../../AGENTS.md) and [architecture](../ARCHITECTURE.md).
