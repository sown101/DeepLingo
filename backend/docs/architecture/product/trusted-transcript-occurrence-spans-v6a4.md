# 6A-4 — Trusted transcript occurrence spans

## Contract and identity

`TranscriptSegment.text` is the exact source container. `LearningObject` is a
single occurrence; `Concept` is the reusable semantic sense. The authoritative
chain is segment → `[start_codepoint, end_codepoint)` → LearningObject ID →
Concept ID/sense. The learner transcript DTO exposes only LearningObject ID and
the paired offsets. It does not expose Concept meaning, grading rubrics,
diagnostics, mastery, or review state. The authenticated library ownership
check runs before the service-role transcript read.

Offsets are zero-based **Unicode code point** indices in the unnormalized,
persisted `TranscriptSegment.text`, with an exclusive end. Python `str` slicing
and PostgreSQL `char_length`/`substring` implement this contract. Dart `String`
substring uses UTF-16 code units, so Flutter converts the received code point
boundaries by iterating `text.runes` before slicing for display. No NFC/NFKC,
case folding, whitespace folding, grapheme segmentation, or token lookup is
allowed to establish occurrence identity. The shared
`test/fixtures/occurrence_unicode_v6a4.json` fixture covers composed `café`,
decomposed `e\u0301`, Japanese characters, and a ZWJ emoji family in Python
and Flutter. The offset may split a grapheme, but it never splits a Unicode
code point; the source slice must still match exactly.

## Resolution and persistence

Candidate extraction asks for the exact `surface_form` and a one-based
`surface_occurrence_index` when the surface repeats. Application code enumerates
all exact matches, including overlaps, and verifies an ordinal or explicit
offset pair against the actual source slice. A single unique exact match needs
no hint. Zero matches, case/whitespace/normalization mismatches, or multiple
matches without a valid hint fail closed before Concept/dictionary writes.
LLM-suggested offsets, where supplied by an internal candidate, are never
accepted without exact source verification. Raw AI diagnostics are not an
offset persistence contract.

New LearningObjects require paired, in-range offsets and exact
`evidence_text == segment.text[start_codepoint:end_codepoint]`. The repository
resolves by Concept/segment/span, reuses an existing occurrence, and allocates
a separate `occurrence_index` for each distinct span. It does not collapse two
`put it off` occurrences into one LearningObject. Enrichment updates only
scores/diagnostics. Once a span is grounded, the database trigger rejects
moving its Concept, segment, evidence, or offsets. A second trigger rejects
editing transcript text while any LearningObject references the segment.
Transcript replacement/versioning is deferred; a new transcript must create
new segments/occurrences instead of mutating grounded text.

Migration `20260924030255_trusted_transcript_occurrence_spans_v6a4.sql` adds
nullable `start_codepoint`/`end_codepoint` to preserve historical IDs, FKs,
ReviewState, and Mastery links. A paired/range check and partial unique index
protect new positions. Backfill sets a span only for a **unique exact**
substring, and only when duplicate historical rows for the same Concept would
not claim that same span. Ambiguous, absent, or conflicting historical matches
remain null/unresolved and are omitted from the learner DTO; no guessed
position is invented. A trigger requires valid spans for all new inserts while
allowing non-identity updates on unresolved historical rows. Operators should
inspect unresolved legacy counts separately before claiming all old content is
highlightable. The guarded development project had zero preexisting
LearningObjects at deployment, so no historical rows were changed there.

## Learner and Flutter behavior

The aggregate transcript read includes LearningObject IDs, span offsets, and
evidence text internally. Before projection, the service rechecks bounds and
exact source slice and omits malformed/unresolved rows. It returns annotations
sorted by `start_codepoint`, `end_codepoint`, LearningObject ID. Overlapping or
nested valid annotations are all retained; they are not merged semantically.
Flutter decodes typed annotations defensively, drops malformed/out-of-range
entries, and visually unions overlapping underline emphasis while retaining
every individual LearningObject ID in the model. Exact independent overlap
tap targets are deferred to 6A-5. Spans are deliberately non-interactive in
6A-4. The active-segment background and row seek remain separate from span
emphasis, and translation/romanization controls remain unchanged. The 6A-3
paused-seek event delay remains player-provider debt, not occurrence evidence.

## Verification and deployment status

The guarded **development** Supabase project `sqlcckgdfxyrepqawahn` received
the previously prepared 5L-4 Concept sense identity migration and this 6A-4
span migration; production was not touched. The existing full semantic smoke
was attempted after 5L-4, but its real Gemini-compatible provider returned
`leakage_violation` for three assessments. Its fixture cleanup completed; no
semantic schema or leakage threshold was weakened. The independent 6A-4
development database smoke (`scripts/smoke_occurrence_spans.py`) passed:
two LearningObject IDs for two `put it off` spans on one Concept; two `bank`
senses on distinct Concepts; mismatched insert rejected; grounded transcript
edit rejected; fixture cleanup verified with zero remaining rows. This is a
persistence/identity proof, **not** a claim that the semantic provider smoke
passed. The script requires both `ALLOW_TEST_SEEDING=true` and an exact
`SMOKE_EXPECTED_SUPABASE_PROJECT_REF` match and refuses production.
Both local migration filenames now match their hosted Supabase migration
versions. The 5L-4 filename was aligned after application without changing
its SQL or semantic design, avoiding a future duplicate CLI `db push` replay.

Verification passed: backend focused 78 tests; full backend 993 passed,
6 skipped; Python compilation, `pip check`, and whitespace diff check;
Flutter video-focused 41 tests, full Flutter 156 tests, `flutter analyze`,
and a debug APK build. Supabase security/performance advisors were checked before
migration; existing unrelated advisories about
[public `pg_trgm`](https://supabase.com/docs/guides/database/database-linter?lint=0014_extension_in_public),
[`mv_video_stats` Data API exposure](https://supabase.com/docs/guides/database/database-linter?lint=0016_materialized_view_in_api),
and [leaked-password protection](https://supabase.com/docs/guides/auth/password-security#password-strength-and-leaked-password-protection)
were not modified in this round. The performance advisor also lists existing
[unused indexes](https://supabase.com/docs/guides/database/database-linter?lint=0005_unused_index);
usage should be assessed over a representative window before dropping any.

## 6A-5 handoff

Concept Interaction should accept a trusted `learning_object_id` from an
annotation, authorize it via the learner's library association, then resolve
the server-side LearningObject → Concept/sense. Do not infer Concept from
selected text. Define deterministic hit-testing for overlaps before making
spans tappable; preserve all individual IDs. Do not expose hidden assessment
authority in the Concept detail response. The 5L-4 database identity is
deployed, but retry the real semantic-provider smoke when provider output is
stable before claiming semantic end-to-end readiness.
