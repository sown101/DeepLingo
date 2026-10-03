# F2 learner language profile

The authoritative active learner language profile is the single primary row in
`v3.user_language_preferences`:

- `language_code` is the learning language used by planner, content filtering,
  sessions, skill state, and review selection.
- `support_language_code` is the language DeepLingo should use for explanations
  and semantic learner responses. It is not necessarily the UI or device locale.
- profile completeness is derived: both codes must be present. There is no
  independently mutable completion flag.

Existing learners retain every language-preference row. The additive F2 column
is nullable, so an existing primary learning language remains readable but the
profile stays incomplete until support language is explicitly chosen. No
language is silently defaulted.

## API and authority

`GET /api/v1/v3/learner/me/language-profile` returns only the two canonical
codes and derived completion. `PUT` accepts only those two codes. Both codes
must exist and be active in `v3.languages`; equality is allowed.

`CurrentUser.id` determines ownership. The service-role repository scopes every
read and mutation to it. Authenticated Data API clients retain own-row SELECT
for compatibility, but F2 revokes direct preference mutations so validation
cannot be bypassed.

## Existing planner and review behavior

The learning-language field remains the existing `language_code`. Changing the
active language promotes or creates another preference row and does not delete
old mastery, skill, session, or review data. Support-language changes do not
alter review identity or reset learner state.

## 5J consumption

Future `text_to_meaning -> TRANSLATION` orchestration can resolve the primary
row by trusted user identity:

```text
source learning language = language_code
required response/explanation language = support_language_code
```

Generation and assessment must load these values server-side. F2 does not add
TRANSLATION generation, prompts, rubrics, or semantic assessment behavior.
