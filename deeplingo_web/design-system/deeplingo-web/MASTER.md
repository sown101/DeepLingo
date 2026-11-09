# DeepLingo Web — Visual System

This file describes what the web app uses today. The values live in code; if this file and the
code disagree, the code is right and this file is out of date.

| Source | Holds |
|---|---|
| `src/design/tokens.css` | Colours, spacing, radius, sizes, fonts and type styles (generated from `tokens.json`) |
| `src/design/components.css` | Motion tokens and shared components (`.dl-*`) |
| `src/design/app.css` | How the design applies to app screens |
| `src/features/**/*.css`, `src/app/navigation.css` | Layout of one screen group |
| `src/styles.css` | Older layout and component rules, written with design tokens. New work goes in the files above |

## 1. Character

Calm and close to the Apple system style: a simple palette, layered depth, purposeful motion, little
text. One mascot appears as the companion. The interface shows what the server recorded and never
implies progress the server has not stored.

## 2. Colour

Use the token, never a literal colour. Light and dark share the same names. Dark applies when
`data-theme="dark"` is set on `<html>`, or when the device prefers dark and `data-theme` is not
`light`.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--blue` | `#0088FF` | `#0091FF` | Brand blue for icons and marks |
| `--blue-strong` | `#1E6EF4` | `#5CB8FF` | Filled primary action |
| `--blue-text` | `#0C60ED` | `#5CB8FF` | Blue text and links |
| `--on-blue` | `#FFFFFF` | `#001A33` | Text on a filled blue surface |
| `--blue-tint` | `#E6F0FE` | `#0A2540` | Secondary action, selected state |
| `--success` | `#34C759` | `#30D158` | Success mark |
| `--success-text` | `#007F2E` | `#30D158` | Success text |
| `--success-tint` | `#E5F7EA` | `#0E2A16` | Success background |
| `--danger` | `#FF383C` | `#FF4245` | Danger mark, active recording |
| `--danger-text` | `#D21328` | `#FF6961` | Danger text |
| `--danger-tint` | `#FDE8EA` | `#3A1214` | Danger background |
| `--accent` | `#FF8D28` | `#FF9230` | Orange accent mark |
| `--accent-text` | `#B64D00` | `#FF9230` | Orange text, warnings |
| `--accent-tint` | `#FFF1E4` | `#3A2208` | Orange background |
| `--bg` | `#F2F2F7` | `#000000` | Page background |
| `--card` | `#FFFFFF` | `#1C1C1E` | Card |
| `--card-raised` | `#FFFFFF` | `#2C2C2E` | Dialog and sheet |
| `--fill` | `#E9E9EE` | `#2C2C2E` | Neutral fill, disabled background |
| `--separator` | `#C6C6C8` | `#38383A` | Hairline |
| `--border-control` | `#8A8A8E` | `#7C7C80` | Input outline |
| `--label` | `#000000` | `#FFFFFF` | Primary text |
| `--label-2` | `#3C3C43` | `#EBEBF5` | Secondary text |
| `--label-3` | `#6C6C70` | `#98989F` | Helper text |
| `--label-disabled` | `#AEAEB2` | `#636366` | Disabled text |
| `--glass` | white 55% | `#2C2C2E` 50% | Floating bars, with `--blur-glass` |
| `--glass-solid` | `#F9F9FB` | `#232325` | Glass surface without blur |
| `--glass-edge` | white 80% | white 12% | Edge of a glass surface |
| `--scrim` | black 28% | black 60% | Behind a dialog |
| `--focus` | `#1E6EF4` | `#5CB8FF` | Focus ring |
| `--fur` | `#B48A5E` | `#B48A5E` | Mascot fur |

Depth tokens: `--shadow-card`, `--shadow-float`, `--shadow-dialog`. In dark mode a card uses a faint
1px ring instead of a shadow.

## 3. Type

The font is the system stack; no web font is loaded. `--font-sans` is for text, `--font-display` for
large titles, `--font-hanzi` and `--font-pinyin` for Chinese. Type styles are classes in `tokens.css`:

| Group | Classes (size/line height in px) |
|---|---|
| Titles | `.large-title` 34/41, `.title-1` 28/34, `.title-2` 22/28, `.title-3` 20/25 |
| Text | `.headline` 17/22, `.body` 17/24, `.callout` 16/22, `.subhead` 15/20, `.footnote` 13/18, `.caption` 12/16, `.tab-label` 11/13, `.stat` 34/40 |
| Chinese | `.hanzi-hero` 64/80, `.hanzi-card` 36/46, `.hanzi-inline` 22/40 |
| Pinyin and meaning | `.pinyin-hero` 22/28, `.pinyin-card` 17/22, `.pinyin-ruby` 11/14, `.meaning` 17/24 |

Headings `h1`, `h2` and `h3` default to the large title, title 2 and title 3 styles.

## 4. Space, shape and size

| Group | Tokens |
|---|---|
| Spacing | `--space-half` 4, `--space-1` 8, `--space-2` 16, `--space-3` 24, `--space-4` 32, `--space-5` 40, `--space-6` 48, `--space-8` 64 |
| Radius | `--radius-sm` 12, `--radius-md` 16, `--radius-lg` 24, `--radius-xl` 32, `--radius-pill` 999 |
| Controls | `--touch-min` 44, `--button-md` 44, `--button-lg` 50 |
| Bars | `--topbar-h` 52, `--agentbar-h` 56, `--tabbar-h` 64, `--tabbar-collapsed` 48 |
| Mascot | `--mascot-icon` 40, `--mascot-card` 96, `--mascot-empty` 160, `--mascot-stage` 280 |
| Other | `--content-max` 720, `--blur-glass` 24 |

Cards use `--radius-lg` with `--shadow-card`. Buttons and chips are pills.

## 5. Buttons

| Class | Use |
|---|---|
| `.dl-btn` | Base button or link: 44px high, pill, 17px semibold. Always add a colour variant |
| `.dl-btn--primary` | The main action of a view |
| `.dl-btn--secondary` | Supporting action, tinted blue |
| `.dl-btn--plain` | Low-emphasis action, text only |
| `.dl-btn--danger`, `.dl-btn--saved` | Destructive action and completed save; defined but no screen uses them yet |
| `.dl-btn--sm` | 32px high and 15px text; the hit area stays 44px |
| `.dl-btn--lg` | 50px high |
| `.dl-btn--block` | Full width |
| `.dl-icon-btn`, `.dl-icon-btn--primary` | Round icon button, 44px |

An icon inside `.dl-btn` is 20px, or 16px in `.dl-btn--sm`.

A disabled button uses `--fill` with `--label-disabled`; a plain one stays transparent. Hover does not
change a button's colour, except a few primary actions listed in `app.css`, which darken. Every
interactive element shows a visible focus ring.

## 6. Motion

Motion explains a change; it is not decoration. Tokens are in `components.css`.

| Token | Value | Use |
|---|---|---|
| `--dur-tap` | 120ms | Press down |
| `--dur-quick` | 200ms | Fades and colour changes |
| `--dur-collapse` | 320ms | Tab bar collapsing on scroll |
| `--dur-nav` | 420ms | Screen and shared-element transitions |
| `--ease-out` | `cubic-bezier(0.2, 0.8, 0.2, 1)` | Press down and fades |
| `--spring-tap` | damping 0.62, response 0.32s | Release after a press, with slight overshoot |
| `--spring-nav` | damping 0.86, response 0.42s | Navigation, almost no overshoot |
| `--press-scale` | 0.96 | Button scale while pressed (`.dl-icon-btn` uses 0.92) |

In use today:

- Buttons, icon buttons and tappable cards scale while pressed and spring back on release.
- The review card enters from the side and flashcards flip. A right answer pulses once; a wrong answer shakes.
- Lists and groups of cards rise in one after another (`.dl-stagger`); the delay stops growing after the eighth item.
- Anything that opens in place animates its height (`.dl-collapse`).
- Filter segments (`.dl-filter`) have one thumb that slides between equal columns.
- Notebook tiles lift on hover and scale down while pressed.
- Progress bars grow from the left, and the Progress chart reveals from left to right.
- The agent panel slides in from the right on wide screens and up from the bottom on phones.
- The mascot breathes during a live conversation.
- Loading uses a skeleton that shimmers or pulses.

When the device asks to reduce motion:

- Pressing dims the control to 70% opacity instead of scaling it.
- Slides, scales and bounces are replaced by fades or removed.
- Repeating animations stop, and transcript following scrolls instantly.

## 7. Accessibility

- Focus is always visible, drawn with `--focus`.
- Touch targets are at least 44px, including `.dl-btn--sm` through its enlarged hit area.
- Text and meaningful controls use `--label`, `--label-2`, `--label-3` or the `*-text` colours.
- Async states are announced with `role="status"`; errors use `role="alert"`.
- Dialogs trap focus, close with Escape and return focus to where it was (`src/lib/modalA11y.ts`).
- Layouts have no horizontal overflow from 320px upward.
