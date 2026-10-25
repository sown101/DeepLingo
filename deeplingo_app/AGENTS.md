# Flutter app

Inherits the root [rules](../AGENTS.md). Former Flutter rules are archived in
`../docs/archive/legacy-rules/app-AGENTS.md` (evidence, not authority).

## Commands

Run from `deeplingo_app/`.

- Static analysis: `flutter analyze`.
- Tests: `flutter test`.

## Cautions

- Use only the Supabase publishable (anon) key. Never add service-role or provider credentials.
- UI, platform, media or auth changes need a check on a device or emulator; say so in your
  report when it was not run.
