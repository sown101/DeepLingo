# React web

Inherits the root [rules](../AGENTS.md). Former web rules are archived in
`../docs/archive/legacy-rules/web-AGENTS.md` (evidence, not authority).

## Commands

Run from `deeplingo_web/`. Scripts are in `package.json`.

- Type check: `npm run typecheck`.
- Unit tests: `npm test`.
- Build: `npm run build`.
- Lint: `npm run lint`.
- Build audit and bundle budget: `npm run audit:build`, `npm run check:bundle`.
- Deterministic browser tests (mocked, no live services): `npm run test:e2e:deterministic`.

## Cautions

- Browser config may hold only the Supabase publishable (anon) key. No service-role, AI,
  database or broker secrets in `VITE_` values.
- Mocked browser tests do not prove live behavior; say which one ran.
