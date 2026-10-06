# DeepLingo Web — Visual System Baseline

Status: curated baseline (DS-1), derived from the shipped Product V1
interface. This document describes what DeepLingo Web **actually uses and
has validated** — it is not a redesign proposal and not a generated theme.

Sources of truth: `src/styles.css` (single token/component file), the
feature components that consume it, the deterministic browser gates
(22 cases: layout, overflow, modal, heading and authority behavior), and the
2026-09 ui-ux-pro-max presentation audit (advisory input; generic
recommendations were filtered — see §14).

Governance: this document describes presentation only. It cannot override
product architecture or server authority (§13). Product semantics and
backend contracts are defined in `/AGENTS.md`,
`/docs/architecture/DATA_AUTHORITY.md` and
[`../AGENTS.md`](../../AGENTS.md) / [`../docs/web-boundary.md`](../../docs/web-boundary.md).

---

## 1. Product visual character

DeepLingo Web is a **calm, content-first, reading/learning-focused**
client for adult/general learners. The interface is **functional rather
than decorative**: surfaces are quiet, text carries the design, and every
color has a semantic job. The UI **presents server truth** — it never
overstates progress, never implies mastery the server has not recorded,
and never fabricates content or learning gain.

Explicitly rejected for this product (audit-verified):

- Claymorphism / neumorphism / glass-heavy surfaces
- Childish education fonts (e.g. Baloo 2 + Comic Neue pairings)
- Decorative 3D controls, gradient washes, AI purple/pink gradient washes
- Gamification by default (XP, streaks, badges, country-flag decoration)
- Fake dashboard analytics or "learning analytics" panels
- Emojis as icons

## 2. Color semantics

Exact tokens from `src/styles.css` (`:root`):

| Token | Value | Meaning |
|---|---|---|
| `--bg` | `#f7f8fa` | page background (near-white cool gray) |
| `--surface` | `#ffffff` | cards, dialogs, transcript panel, topbar |
| `--text` | `#1a202c` | primary text |
| `--muted` | `#5f6a7d` | helper/meta text, labels, translation lines (4.89:1 on white — AA) |
| `--border` | `#e2e8f0` | hairline borders on all surfaces |
| `--primary` | `#2563eb` | **action/interaction blue** |
| `--primary-text` | `#ffffff` | text on primary |
| `--accent` | `#7c3aed` | **learning-object purple** (markers only) |
| `--success` | `#15803d` | ready / correct |
| `--danger` | `#b91c1c` | failed / error |

### Critical semantic rule

**BLUE = navigation / action / interaction / focus.**
Primary buttons, links, active navigation, selected-option borders and the
focus-visible ring are blue.

**PURPLE = inspectable language / learning-object marker.**
Purple appears exactly three times, always marking language the learner can
inspect: the transcript occurrence underline, the practice cloze blank, and
the Concept sheet expression. **Purple must never become a generic button,
CTA or action accent.**

### Non-token colors currently in use (normalization candidates)

These literals recur and are *proposed* for token promotion in a future
round — they are documented, not yet renamed:

- Primary tint `#eef2ff` (active nav pill, selected MCQ option, active
  transcript row) → candidate `--primary-tint`
- Secondary-button border `#c7d2fe` → candidate `--primary-tint-border`
- Partial-feedback amber `#b45309` → candidate `--warning`
- Error banner surface/border `#fef2f2` / `#fecaca` → candidates
  `--danger-surface` / `--danger-border`

Status colors without tokens: processing/pending use `--muted` (neutral,
deliberately not a spinner color); there is no separate "processing" hue.

## 3. Typography

Font family: **system stack only** — `system-ui, -apple-system, "Segoe UI",
Roboto, sans-serif`. No webfont is loaded. Do not introduce a new family
without evidence.

Roles (sizes are the current computed values; heading sizes are browser
defaults, intentionally unstyled):

| Role | Current | Notes |
|---|---|---|
| Page title | `h1`, browser default 2rem/700 | one per page ("Home", "Library", …); sign-in uses the brand wordmark as `h1` |
| Section heading | `h2`, 1.5rem/700 | Home cards, Review available, learning-language card |
| Card/activity heading | `h2`/`h3` content headings | library card titles are `h2` (valid h1→h2 order); activity headings ("Complete the sentence") are `h2` |
| Body | 1rem, `--text` | transcript rows use `line-height: 1.5`; cloze text 1.15rem/1.6 |
| Helper/meta | `--muted`, 0.8–0.9rem | labels, metadata lines, caveats, `dt` labels |
| Learner-response / learning-object emphasis | purple per §2; concept expression 1.3rem/700 | see §9 |
| Brand | `.brand` 1.1rem/700, primary blue | wordmark link in the topbar |

## 4. Spacing

Measured rhythm in the shipped UI (px, from `styles.css` usage counts):

- **4** — micro (concept `dt` rhythm, library title margin, topbar row gap)
- **6** — small internal gaps (toggles, nav padding, focus ring offset context)
- **8** — tight stacks (`.stack.tight`), control gaps, small buttons
- **10** — compact control padding (inputs 10px/12px, transcript rows, buttons)
- **12** — default component spacing (`.row`, grid gaps, section rhythm)
- **16** — standard stack/grid gap, dialog padding, content side padding
- **18–20** — button padding, card padding
- **24** — topbar/content padding, watch grid gap
- **40** — empty-state padding (documented exception)

There is no `--space-*` token set today; values are written directly in
`styles.css`. The rhythm is consistent enough to stay as-is; if tokens are
introduced later, the canonical scale should be
**4 / 8 / 12 / 16 / 24 / 40** with 6 / 10 / 14 / 18 / 20 documented as
control-internal exceptions. Do not refactor spacing as a drive-by; token
promotion is a separate approved change.

## 5. Radius / surfaces / layers

- **Control radius: 8px** — inputs, buttons, option rows, thumbnails
- **Card/dialog radius: 12px** (`--radius`) — cards, banners, transcript panel
- **Micro radius: 4px** — skill progress bars
- **Borders:** 1px `--border` hairlines define all surfaces; **no shadows
  are used anywhere** — elevation is expressed by border + backdrop
  (dialogs) only
- **Surface layering:** page `--bg` → `--surface` cards → sticky topbar
  (`z-index: 10`) → modal backdrop `rgba(15,23,42,0.45)` +
  `z-index: 50` over everything
- Dialog width: `min(480px, 100%)`, max-height 90vh, scrolls internally

## 6. Buttons and controls

Semantic variants (`.btn` base: inline-flex, 8px radius, 10px/18px padding,
600 weight):

| Variant | Look | Use |
|---|---|---|
| `.btn.primary` | blue fill, white text | the one main action per view (Sign in, Continue in Library, Watch, Start review, Import) |
| `.btn.secondary` | primary-tint fill, blue text, tint border | adjacent supporting actions (Practice, Open Review, Cancel-adjacent Import) |
| `.btn.ghost` | surface fill, hairline border, muted text | low-emphasis utilities (Refresh, Back to detail, Sign out, Close) |
| `.btn.link` | no border/fill, blue text | inline text actions (sign-up toggle) |
| `.btn.small` | 4px/10px padding, 0.85rem | compact utilities (Follow playback) — measured 120.6×28px, meets the 24px minimum |

Form controls: 10px/12px padding, 8px radius, 1px `--border`, white fill;
labels are 0.9rem muted with `htmlFor`/`id` pairing. Selected MCQ options:
primary-tint fill + primary border.

Required states:

- **Focus-visible:** 3px solid `--primary` outline, 2px offset, on every
  interactive element (enforced globally in CSS; blue per §2)
- **Disabled:** opacity 0.55 + `cursor: not-allowed`; the label names the
  busy state ("Submitting…", "Importing…") — do not invent spinners
- **Loading/busy:** button disabled + adjacent `role="status"` text for
  async phases
- **Minimum target:** 24 CSS px in both dimensions (WCAG 2.2); measured
  smallest control is 28px — do not shrink below this

Do not invent new action types or variant colors.

## 7. Async / state presentation

Text-first, honest states — every async surface has a visible, announced
state; conditions come from the server, never from the client:

| State | Presentation |
|---|---|
| Loading | `role="status"` text ("Loading…", "Checking review availability…"); buttons disabled while in flight |
| Processing | muted `role="status"` lines on Library cards ("Processing…", "Preparing learning material…") — no fake progress bars |
| Empty | `.empty-state` card with heading + explicit next action ("Your Library is empty" → Add video; "No review is due") |
| Error | `role="alert"` text with safe copy + explicit Retry button; error cards use the danger surface; no raw diagnostics |
| Retry | explicit Retry buttons scoped to the failed step; authoritative retries only (same session / same receipt) |
| Completed | only on explicit server `status = completed` ("Practice complete / Your progress has been saved.") |

Practice keeps the exact server `completed_count` / `activity_count` wording in
a compact bordered count surface labeled "Practice progress". It does not
derive a current activity number or use a progress bar. Review's available
card changes in place to an announced starting state while its start request
is pending; availability and generic loading are not shown together.

**Critical rule:** absence of activity, a loading phase, or a failure must
never be styled as completion. Completion rendering requires the server's
explicit terminal status (W02). Local media position/errors are not
Evidence and never render as success/failure of learning.

## 8. Modal / dialog behavior

Proven pattern (shared `useModalDialog` hook; used by Concept sheet and
Library Import dialog — see `src/lib/modalA11y.ts`):

- `role="dialog"` + `aria-modal="true"` + accessible name
  (`aria-labelledby` heading or `aria-label`)
- Focus moves **into** the dialog on open (container, or a child with
  `autoFocus` is respected)
- Tab / Shift+Tab cycle inside the dialog; focus cannot leak to the page
- Escape closes (unless a flow disallows it)
- Focus restores to the element focused before open — captured at first
  render, before `autoFocus` can apply
- Backdrop: `rgba(15,23,42,0.45)` over `z-index: 50`; dialog scrolls
  internally at `max-height: 90vh` and stays usable at 320px
- Closing never mutates learner state

## 9. Transcript / learning-object presentation

- Rows are clickable (`role="button"`, keyboard operable via Enter/Space)
  and seek the player to the persisted `start_ms`
- The active row (server-timed `[start_ms, end_ms)`) gets the primary-tint
  background; timing and overlap resolution live in `SegmentResolver`
- **Learning objects:** trusted `[start_codepoint, end_codepoint)` spans
  converted code-point → UTF-16 (never text search) render with the purple
  2px underline; taps open the Concept sheet and pause playback; overlapping
  spans are all preserved (chooser behavior)
- **Translation** renders as a muted line with `lang="<support language
  code>"` from the server model when present; **romanization** likewise as
  muted secondary text; neither is ever inferred or machine-generated
- Long text wraps (`overflow-wrap: anywhere` on library card text; 1.5 line
  height in rows); no horizontal overflow at 320px
- **No visible-text Concept inference:** only trusted span taps open the
  sheet; selected/highlighted text alone never triggers lookup

## 10. Responsive rules

Proven by deterministic browser gates (no-horizontal-overflow assertions at
each width):

- **320px:** no horizontal overflow anywhere; topbar is two clean rows
  (brand + Sign out / full-width nav); Library card text with long
  unbroken localized tokens wraps (`overflow-wrap: anywhere`)
- **390px:** same guarantees; single-column layouts comfortable
- **~768–900px:** Watch collapses to one column below 900px (player above
  transcript); library thumbs shrink to 90px; skill rows compact
- **≥1024px (desktop):** Watch is a two-column grid (player 1.4fr /
  transcript 1fr) with `align-items: stretch` so the transcript column
  fills the row height; content is centered at `max-width: 1200px`
- **Dialogs** remain usable at all widths (`min(480px, 100%)`, internal
  scroll)
- Viewport meta is `width=device-width, initial-scale=1`

## 11. Motion

- Motion is **functional only** — there is no decorative animation in the
  product
- Transcript auto-follow scrolls (smooth by default; instant when
  `prefers-reduced-motion: reduce`), suspended by manual scroll and resumed
  by the explicit Follow control
- A global `@media (prefers-reduced-motion: reduce)` guard forces
  `scroll-behavior: auto`
- No requirement for entrance/exit animation; do not add decorative motion

## 12. Accessibility baseline

- Visible focus: 3px blue outline, 2px offset, on every interactive element
- Semantic headings: one `h1` per page, section `h2`s, valid order
  (library card titles `h2`)
- Labelled regions: `aria-label` on the transcript region and primary nav;
  `htmlFor`/`id` pairing on all inputs
- Async announcements: `role="status"` (loading/processing) and
  `role="alert"` (errors/failures); busy buttons disabled with named states
- Modal lifecycle: focus in / trap / Escape / restore (§8)
- Contrast: body text and helper text meet AA on their surfaces
  (muted-on-white measured 4.89:1)
- Keyboard operability: transcript rows, occurrences, options and dialogs
  are fully keyboard operable
- Resilient text: long/unbroken tokens wrap without clipping at 320px and
  under text scaling
- Language attributes: `lang` set from trusted server metadata when present
- **No WCAG certification is claimed** — this is an engineering baseline

## 13. Authority boundary

This design system documents presentation. It cannot and must not override
product architecture: the UI never invents or implies **mastery, FSRS
state/ratings, due dates, scores, Evidence, activity selection, ReviewMode,
expected answers, Concept identity or completion**. Those are server-owned
(see `/AGENTS.md`, `/docs/architecture/DATA_AUTHORITY.md`). Any visual
treatment that would display an inferred value from any of those
categories is a boundary violation, not a style choice. Where the UI shows
scores, it shows server projections with honest caveats (Progress:
"practice estimates… not certifications").

## 14. Do / Don't examples

**DO**

- Blue primary button as the single main action of a view
- Purple underline/blank/expression for inspectable language
- Muted `role="status"` processing line while the server works
- Explicit, scoped Retry button on a safe error card
- Progress wording: "practice estimates … not certifications"
- Empty states with a heading and a concrete next action
- `lang="vi"` on a server-provided Vietnamese translation

**DON'T**

- Purple CTA or purple focus ring as decoration (purple = marker only)
- Fake mastery ring, XP counter, streak or badge for visual interest
- Country flags as language decoration
- Rendering an empty/loading/failed activity as complete
- Inferring a translation or language code that the server did not send
- Client-computed analytics panels styled as authoritative progress
- Glass/clay surfaces, gradient washes, emoji icons
- Removing the focus outline without an equivalent replacement
- Spinners with no status role, or blank screens while data loads

---

*Baseline created by DS-1 from the shipped interface. Any future change to
tokens, states or semantics must update this document in the same round.*
