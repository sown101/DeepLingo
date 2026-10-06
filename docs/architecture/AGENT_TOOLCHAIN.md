# DeepLingo agent toolchain (6B-0B)

Status: **PASS WITH DEBT**, 2026-09-29. This is a workflow audit, not a runtime dependency or a claim that external tool installation improves every task. See [pre-install machine snapshot](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/agent-toolchain-preinstall-v6b0b.md) for measured local evidence. No backend, Flutter, React, API, migration, or hosted database change is authorized here.

## Authority

6B-2F-C2 runtime clarification: owner selected Linux + Celery prefork for Content
workers. Ubuntu WSL local qualification dependencies were authorized backend
execution setup, not installation of agent toolchains/plugins. Windows native
threads remain NOT RELIABILITY QUALIFIED; never substitute their convenience
command for the canonical Linux worker. No Docker is required for local WSL
proof, and no hosted rollout follows automatically.
[Canonical command/local proof boundary](../runbooks/content-worker.md).

The root [constitution](../../AGENTS.md), accepted [ADRs](adr/README.md), canonical architecture documents, and nearest module `AGENTS.md` govern DeepLingo. A task request follows them; optional external skills follow the task. Platform safety and explicit authorization still apply. A skill cannot create a new business owner, rewrite an ADR, weaken assessment authority, start a microservice, or turn a diagnostic into permission to edit. Stop and ask the project owner if an external workflow requires that.

Codex is the primary coding agent. OpenCode is an occasional secondary coding tool, never a DeepLingo runtime LLM provider. Antigravity is optional for presentation work. Each harness has its own discovery/install mechanism; a skill present in one does not imply it works in another. Avoid copying external skill bodies into `AGENTS.md`.

## Retained capabilities and harness status

| Capability | Codex | OpenCode | Antigravity | Use / update / non-use |
|---|---|---|---|---|
| DeepLingo governance | root + nearest `AGENTS.md` | verify harness reading before use | verify harness reading before use | Always read relevant ADR/docs before boundary changes. Edit only by owner-approved governance task. |
| Native implementation, debugging, review, verification | Codex CLI/desktop; native tools and user-level system skills | CLI not found on PATH in this audit | `agy.exe` present | Default. No extra planner. Use focused tests and module rules; do not mistake generic review for security certification. Codex desktop/CLI update is separate from this repo. |
| Supabase integration | existing `supabase@openai-curated-remote` plugin/cache | not verified | not verified | Only for Supabase-scoped tasks. Never treat installed connector as live-environment authorization. Update through Codex plugin UI/manager. |
| UI/UX Pro Max | not installed in Codex | existing `deeplingo_web/.opencode/skills/ui-ux-pro-max` (discovery not independently verified because OpenCode CLI absent) | not installed | Use only on explicitly scoped React/Flutter presentation tasks, after existing DeepLingo design tokens and frontend rules. Existing project copy has read-only React, Flutter, accessibility and UX search data. Update only after reviewing upstream and project ownership. Never run `--persist` or `--force` without authorized design-doc scope. |
| Existing React visual skills | not installed | seven project `.opencode/skills` directories: banner-design, brand, design, design-system, slides, ui-styling, ui-ux-pro-max | not verified | Pre-existing user work, not newly installed or duplicated. Confirm OpenCode discovery before relying on them. |

No third-party 6B-0B skill is retained as an always-on Codex dependency. No gstack, ECC, Karpathy or Matt skill is currently installed by this round. This is intentional except the Matt selective-install attempt, which remains unverified because the GitHub download failed twice on DNS.

## Selection and overlap matrix

Choose **one default** per capability. Optional tools do not silently add another approval/planning cycle. For cross-cutting risk, use the existing owner-specific test gates.

| Capability | Preferred default | Optional/on-demand; avoid overlap |
|---|---|---|
| Planning | DeepLingo task + architecture/ADR constraints; brief Codex plan when needed | Do not chain Superpowers brainstorm, Matt spec, gstack autoplan and ECC plan. |
| Brainstorming | Codex conversation with explicit owner decisions | External interview only if owner requests it. |
| TDD | Component's own focused tests / red-green when a bug or new invariant needs it | No blanket TDD ceremony for docs/read-only work. |
| Debugging | Reproduce, isolate, minimally fix, regress with Codex | No extra debugging workflow if deterministic failure already identified. |
| Architecture review | Canonical docs + accepted ADRs + ownership mapping | External design vocabulary may inform, not rename DeepLingo owners. |
| Implementation | Codex surgical vertical slice | No automatic subagents or second planner. |
| Code review | Codex native review against task/ADR/test evidence | gstack review only after a future separate install/qualification. |
| Security review | Threat/authority checklist + targeted tests and human review | gstack CSO/ECC not installed; no security certification claim. |
| QA | Component regression plus required live gates | gstack QA not installed; use existing Playwright/device procedures. |
| Browser testing | Existing React Playwright deterministic/live gates | Do not import browser cookies into a third-party browser for ordinary QA. |
| Benchmarking | Fixed non-production prompts, exact CLI metrics when exposed | Do not compare runs with unequal scope/network conditions as causal proof. |
| UI design | Existing client design system + module rules; optional existing UI/UX Pro Max in React OpenCode | Skill suggestions never override tokens, accessibility tests or server-owned pedagogy. |
| Release | DeepLingo definition of done, regression and deployment authorization | gstack ship/deploy not installed or authorized. |

## Context efficiency and conflicts

- Keep root and nearest module `AGENTS.md` as the main project instructions. A skill description is only a conditional pointer; load its body only when the task matches. Do not add external rules to every prompt or `AGENTS.md`.
- For a small task, inspect the narrow relevant files and tests. The read-only baseline small-bug benchmark used 38,061 CLI-reported tokens after broad exploration; the same fixed prompt with Superpowers installed used 35,255. That single difference does **not** establish a speedup. A no-tool architecture/review/debug prompt used about 6.0–6.2k baseline; the Superpowers debugging rerun used 18,118 amid Codex network timeouts. Latency and token causality are inconclusive.
- Fixed read-only benchmark comparison (CLI-reported tokens):

  | Prompt | Baseline | Superpowers installed | Outcome |
  |---|---:|---:|---|
  | A — hypothetical small Attempt bug | 38,061 | 35,255 | Both gave a surgical, authority-correct plan; both explored broadly. |
  | B — assessment/review ownership | 6,116 | 6,121 | Both respected modular-monolith ownership. |
  | C — changed-UUID retry review | 6,210 | 6,143 | Both found the actionable idempotency fault; post run used one consolidated P1 finding. |
  | D — deterministic lost-response debug | 6,052 | 18,118 | Both found root cause and minimal fix; post run had service timeouts, so cost is confounded. |

- User-facing skill count is a proxy, not full context length. Codex CLI reported token use for these eight sessions; always-loaded source text, desktop context and OpenCode/Antigravity token usage were **NOT DIRECTLY MEASURABLE** in this audit. Record tool/subagent calls and benchmark quality when comparing future changes.
- If two skills trigger, select the narrower skill that serves the authorized task; do not run overlapping planners or reviewers. If a skill asks for extra agents, network/browser access, issue-tracker writes, repo changes or new authority beyond the task, omit that step or request authorization. DeepLingo governance wins any architecture conflict.

## Evaluated tools and disposition

| Tool | Evidence / decision | Security and update notes |
|---|---|---|
| [Superpowers](https://github.com/obra/superpowers) | Codex marketplace `6.4.2` installed **temporarily**, 15 skills discovered in its bundle, four fixed read-only prompts rerun, then **removed**. Answers remained governance-compliant but did not improve measured benchmark quality. Its `using-superpowers` skill says to check skills for every conversation and contains automatic process requirements; this conflicts with the desired low-ceremony default. | Installed Codex manifest had `hooks: {}` and no MCP/executable payload beyond skill scripts inspected by path. Use official marketplace if reconsidered; compare same prompts after network stabilizes. `codex plugin remove superpowers@openai-curated-remote` returned success; cache path absent and user `config.toml` hash restored/unchanged. |
| [Matt Pocock skills](https://github.com/mattpocock/skills) | Evaluated selective `writing-for-agents` as a potentially distinct context-pointer skill. Its official repo also contains design/spec/ticket skills, but the design vocabulary partly overlaps canonical docs and spec/ticket flows may publish/change tracker or docs. The built-in selective installer failed twice resolving GitHub; **not installed**. No claim of improvement. | Do not install whole pack. Revisit one exact skill with a pinned version or reviewed path after network returns; inspect its full body before use. The installer copies a selected folder only. |
| [gstack](https://github.com/garrytan/gstack) | **Not installed**. Review/CSO/QA are plausible on-demand gates, but the Codex setup registers a broad skills set and builds browser tooling; review skill expects gstack preamble/runtime. Current native review + project gates suffice for now. Autoplan/ship are disabled by non-installation. | Do not run `./setup` merely to try a review. Browser/cookie import and outside-agent review require separate explicit consent/security review. |
| [ECC](https://github.com/affaan-m/ECC) | **Evaluated last; not needed currently**. Its Codex package advertises 281 skills, a default Chrome DevTools MCP server and a SessionStart hook. It overlaps planning/TDD/review/security and would expand the active surface without a demonstrated gap. | No ECC rules, hook, MCP or binary installed. Reassess only an exact unique capability, not full profile. |
| [Karpathy-inspired guidelines](https://github.com/multica-ai/andrej-karpathy-skills) | **Absorbed into DeepLingo `AGENTS.md`; no install.** Think first, simple sufficient design, surgical edits and verifiable success criteria are already explicit. | No duplicate always-loaded file. |
| [UI/UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) | Existing React OpenCode copy retained unchanged. Read-only local searches returned relevant modal-focus, React focus-restoration and Flutter screen-reader guidance. Not duplicated in Codex/backend/Antigravity. | Local script uses standard-library Python and bundled CSVs for the tested search paths; no network was needed in those tests. Treat data as advice, not project authority. |

## Installation, triggers and rollback

The pre-install snapshot records plugin inventory and hashes without secrets. Superpowers was the only successful installation in 6B-0B and has been removed. The Matt installer did not create a target directory. No other tool was installed or removed. Codex user config SHA-256 remained `0AA23148F98FE5D968FDFDEF1D96B5F39B59E99B8A126614DED25F75BE770526`. Root `AGENTS.md` gained one link to this document (final SHA-256 `30A0BC1F104D3AE8312B6D66470E8C4AF11CAFB52CCE1812BFB516230E2A194C`); backend `AGENTS.md` updated its stale 6B-0B status and linked here (final SHA-256 `8546FFA782767B2BF8BAC80E37DFFAD5D256DB7D64B63FAFA3A78B2EED3ED061`). Flutter and React `AGENTS.md` hashes remained at their snapshot values.

If Superpowers is later deliberately installed, remove only `superpowers@openai-curated-remote` via Codex plugin manager/CLI; verify it is absent from the plugin list and cache, then compare config/governance hashes to the snapshot. For a future selective user skill, record exact folder/version/hash and remove only that folder after validating its resolved path. Never delete `~/.codex`, repo root, shared plugin cache, or user `.opencode` trees wholesale. Preserve pre-existing React `.opencode` content.

Auto-trigger status: DeepLingo `AGENTS.md` remains always-on by harness convention. Codex system/plugin skill descriptions are available according to the active harness, but only relevant bodies should be read; this round did not add an always-on external rule. Superpowers' own always-conversation trigger is inactive because removed. UI/UX Pro Max has UI-only trigger wording inside the React `.opencode` skill, but actual OpenCode invocation is unverified. Antigravity reported no imported plugins. Existing Codex MCP names were `node_repl` and disabled `cua_repl` in the user config; no DeepLingo-specific hook trust entry was observed. The existing Supabase plugin remains independent of these candidate frameworks.

## Verification and remaining debt

- Four baseline and four post-Superpowers `codex exec --ephemeral -s read-only` prompts completed; no production edits, tests, live services, subagents, browser sessions or database mutations. CLI reported exact token counts in the snapshot and above. Network timeouts affected the post-install comparison; do not infer plugin cost from the 18,118-token outlier.
- A final fresh CLI session after rollback explicitly read DeepLingo root/backend governance and produced an authority-correct owner/precedence answer. It did not invoke an irrelevant UI skill, planner, subagent or product service. It reported that ordinary Codex review/security/QA requests are possible, but no **dedicated** review, security or QA skill/tool was exposed in that session; Codex Security was available to install, not installed. The session used 14,899 CLI-reported tokens amid remote catalog/analytics failures. A fresh **desktop** Codex session was not independently verified; CLI is the tested Codex surface. No fresh OpenCode run was possible because executable was absent; no OpenCode installation was attempted.
- Existing UI skill searches passed read-only for UX, React and Flutter. Flutter project discovery by OpenCode/Antigravity is unverified. No UI production code changed.
- This document, the pre-install audit and two tiny `AGENTS.md` pointer/status edits are the only authored repository files. Existing external-skill precedence was not changed. Verify links and scope before treating the record as done.

Do not start 6B-2 from this document. The owner may authorize that reliability round separately after deciding whether the remaining toolchain debt matters.
