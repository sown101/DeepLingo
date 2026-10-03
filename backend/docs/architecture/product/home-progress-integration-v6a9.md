# 6A-9 Home / Progress integration

Home and Progress are read-only Flutter V2 projections of existing authenticated
learner APIs. Neither route starts a Review or LearningSession merely to display
status.

| UI concern | Existing authoritative source |
| --- | --- |
| Review available / none | `GET /learner/me/review-queue?max_items=1` |
| Continue learning entry | `GET /learner/me/library/videos` |
| Broad progress | `GET /learner/me/skills` |

The Review preview is a bounded availability check, not a complete due count.
Home links to the existing Review route and Library route. It does not rank
content; Library owns video selection and LearningSessionBloc owns Practice.
Progress shows only skill rows with `sample_count > 0`, so onboarding-created
zero-evidence rows are not presented as assessments. Speaking and pronunciation
remain absent until supported evidence exists. Server score is presented as a
practice estimate, with sample count and an explicit non-certification caveat.

The existing concept-mastery read route requires a Concept ID and returns
internal identifiers. 6A-9 intentionally does not enumerate or flatten
ConceptMastery; a learner-safe aggregate can be considered in a later scope
only if product evidence requires it.

Home and Progress reload their GET projections when their routes are entered.
Both expose manual refresh and retry. Returning from Review, Library, or
Practice through the shell creates a fresh route load, so the screens do not
cache pedagogical authority. Errors show learner-safe text and never mutate
mastery, skill state, or ReviewState. No backend route, schema, migration, or
ReviewBloc/LearningSessionBloc ownership changed.
