# Agent toolchain

How coding agents and optional tools relate to DeepLingo governance. Coding tools are
never DeepLingo runtime dependencies or providers. The 6B-0B evaluation (2026-09-29)
with its benchmark details is [preserved at commit 12eeee3](https://github.com/sown101/DeepLingo/blob/12eeee3/docs/architecture/AGENT_TOOLCHAIN.md).

## Governance

- The root [constitution](../../AGENTS.md), accepted [ADRs](adr/README.md), canonical
  architecture documents and the nearest module `AGENTS.md` govern every agent. A task
  request follows them; skills and plugins are advisory only.
- Agents in use: Codex and Claude Code as coding agents; OpenCode occasionally;
  Antigravity optionally for presentation work. Each harness reads `AGENTS.md`;
  verify that before relying on a new harness.
- OpenCode is a coding tool, never a runtime LLM provider (see
  [AI provider policy](AI_PROVIDER_POLICY.md)).
- Do not install agent toolchains, plugins or skills unless the task explicitly
  authorizes it. Backend runtime setup (for example the Linux worker environment in the
  [content worker runbook](../runbooks/content-worker.md)) is not agent tooling.

## Retained tools

| Tool | Where | Use |
|---|---|---|
| Project OpenCode skills | `deeplingo_web/.opencode/skills/` (banner-design, brand, design, design-system, slides, ui-styling, ui-ux-pro-max) | Optional UI/UX guidance for web presentation work. Suggestions never override the client design system, accessibility tests or server-owned pedagogy. |
| Supabase connector/plugin | agent-level | Supabase-scoped tasks only. An installed connector is not authorization for live mutations. |

No third-party workflow skill (Superpowers, gstack, ECC and similar) is retained;
the useful parts of "think first, simplest sufficient design, surgical edits" are
already in the root constitution.

## Working rules

- Choose one default per capability; do not chain overlapping planners, reviewers or
  brainstorming workflows.
- Load a skill body only when the task matches it; keep `AGENTS.md` the main context.
- Verification follows the component's own gates (backend pytest + import-linter,
  Flutter analyze/test, web typecheck/test/build/e2e), not a tool's checklist.
- Never import browser cookies or credentials into third-party tooling for routine QA.
