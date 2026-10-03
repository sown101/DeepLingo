# 6B-0B pre-install local agent-toolchain snapshot

Captured 2026-09-29 (Asia/Saigon), before adding any 6B-0B tool. This is a local-machine audit, not a portable dependency manifest. No credentials or config values are recorded.

## Baseline

- Codex CLI: `0.158.0-alpha.2.1` from the Codex desktop installation. `codex plugin list --json` reported eight installed/enabled plugins: documents, pdf, spreadsheets, presentations, template-creator (local primary runtime); supabase, openai-templates, plugin-management (remote cache). No Superpowers, Matt, gstack, ECC or Karpathy installation was found in `~/.codex/skills`.
- Codex system skills: imagegen, openai-docs, plugin-creator, review-agent, skill-creator, skill-installer. `~/.codex/AGENTS.md` is empty. User config defines node_repl and disabled cua_repl MCP entries, built-in plugin settings, and hook trust records for an unrelated repository; no DeepLingo hook entry was observed. Do not copy the user config into source control.
- `opencode` executable was not on PATH. Existing project-scoped `deeplingo_web/.opencode/skills`: banner-design, brand, design, design-system, slides, ui-styling, ui-ux-pro-max. Their provenance and runtime discovery remain to be verified. No duplicate UI skill should be installed there.
- `agy.exe` exists. Antigravity has built-in skill directories. No third-party 6B-0B installation was found in the inspected Antigravity directories.
- No evaluated tool name appeared as a Codex skill junction/symlink at snapshot time. Existing React `.opencode` content belongs to the preexisting dirty worktree and is untouched.

## SHA-256 fingerprints (no file contents)

| File | SHA-256 |
|---|---|
| root `AGENTS.md` | `D39252D659A82714ABDE3A01FE644CB6616408FA2754680A674F2F59FFA26124` |
| backend `AGENTS.md` | `510702EF2C0357A3212267F242CF58E86A1BE85144C8B543F683AC2757725B1E` |
| Flutter `AGENTS.md` | `EF6E45EF655C97666C86931786CF7635F8F3B2D4A78B69047E6AE379F3DE60BF` |
| React `AGENTS.md` | `CDDB67A1BB0EBA371C099887D4C8A6C5C0126FB23962507F1E38867A0F835FA2` |
| user Codex `AGENTS.md` | `E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855` |
| user Codex `config.toml` | `0AA23148F98FE5D968FDFDEF1D96B5F39B59E99B8A126614DED25F75BE770526` |

## Read-only baseline prompts

- A: hypothetical duplicate Attempt after lost response; Codex explored the repository despite the narrow request, made no edits, gave an authority-correct surgical plan; CLI reported 38,061 tokens. This is a measured high exploration cost, not a per-task norm.
- B: assessment-versus-review ownership, no tools; correct owner separation and current/target distinction; 6,116 CLI-reported tokens.
- C: synthetic React changed-UUID retry review, no tools; two actionable high-severity findings, no speculative finding; 6,210 reported tokens.
- D: synthetic lost-response debug, no tools; reproduced causal path, minimal fix and verification; 6,052 reported tokens.
- All four used fresh `codex exec --ephemeral -s read-only` sessions with no new 6B-0B skill; no production files or services were changed. CLI emitted PowerShell shell-snapshot and existing plugin icon warnings. Shell commands were invoked only in A.

Rollback baseline: preserve the above original skill/plugin/config state. Any subsequent user-level installation should be removed by exact installed plugin/skill identity, not by deleting broad configuration directories.
