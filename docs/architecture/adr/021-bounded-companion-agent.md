# ADR-021 — Bounded Companion Agent: Read-Only Tools, Study Plan and Proposals

## Status

ACCEPTED by the project owner, 2026-10-16. Drafted the same day on a request to analyse the
companion against a complete agent architecture and to plan the missing parts. Phase G0 of the
[companion agent plan](../../product/COMPANION_AGENT_PLAN.md) is implemented (content-free trace,
eval harness and a development baseline, see the
[runbook](../../runbooks/companion-eval.md)); nothing else is implemented, and each later phase is
its own task needing owner approval. It extends
[ADR-018](018-voice-companion-conversation.md) (decision 5 reserved "tool use … limited to
server-defined, read-only functions" and "a later planner ADR") and never weakens
[ADR-003](003-server-owned-learner-authority.md), [ADR-006](006-assessment-learner-review-separation.md)
or [ADR-014](014-speaking-practice.md). Anything that would make the companion produce
Evidence needs a separate ADR (product vision phase P4). The delivery plan, evaluation
method, UX and metrics are in the
[companion agent plan](../../product/COMPANION_AGENT_PLAN.md).

G0 and G0b findings (development, `gemini-3.5-flash-lite`, 2026-10-16): from a developer machine the
opening call looked dominated by database context (median 7.3 s, up to 34 s), but those stalls were
the developer machine's network path. G0b cut sequential reads (turn 4 to 1, start 11 to 7 or 15 to
5); measured from the GCP VM after G0b, context is p50 52 ms and a whole call p50 2.1 s, p95 3.1 s.
The model call (about 1.7 s) is now most of a turn, so a tool step costs roughly one more model call.

G1 (daily study plan, section 5) is implemented in code and tests, 2026-10-17: migration
`20261017090000_companion_study_plan_adr021.sql` (applied to the development project
`sqlcckgdfxyrepqawahn` only, 2026-10-16, with the owner's approval),
`GET /learner/me/plan?day=`, `POST /learner/me/plan/items/{id}/accept|dismiss`, prompt
`companion-plan-v1` (wording only, template fallback), and a "Today's plan" card on web and Flutter
Home. Scope decisions for G1: the plan window is one day named by the learner's local date (within one
day of UTC today); the weekly goal is not built yet (plan section 8, decision 3, is still open);
proposals are review, a conversation about the newest ready video, practice on that video, saved
words, or adding a first video, at most three within 15 minutes.

Live check on development (2026-10-16, through the real routes and wiring with only authentication
replaced, `gemini-3.5-flash-lite`): the first open composed review (3 items), a conversation about the
newest ready video and practice on that video, with a model-written Vietnamese intro and reasons; one
reason the checks rejected kept its template. A second open returned the same stored plan; accept was
idempotent, dismiss after accept was refused (409), another learner got 404 on the owner's proposal, a
learner without a language profile got 409 and a far day 422. RLS let the owner read their rows and
another authenticated learner none; `anon` and `authenticated` have no write grant and no RPC execute.
The Supabase security advisor reported nothing for the new tables. The test plan was deleted afterwards.
Deployed 2026-10-16: backend image `rev16` (commit `281004c`) on the cloud VM (health OK, plan routes
return 401 without a token, no errors in API or worker logs) and the web build on Firebase Hosting.

## Context

Analysis of the code on 2026-10-16 (`CompanionService`, `companion-turn-v1`,
`companion-memory-v1`) against the usual parts of an agent:

| Part | Today | Gap |
| --- | --- | --- |
| Loop (decide → act → observe) | One model call per turn, one bounded retry on contract failure | No multi-step reasoning with observations |
| Tools | None; the server decides what the model sees | The model cannot ask for a dictionary sense, due items or a past error |
| Planning | Entry point and 12 offered items chosen by the server per session | No cross-session goal or plan; `PlannerService.plan` is intentionally unimplemented (debt A15) |
| Memory | Consented notes written once per session, read as a few lines in the ticket | No retrieval by relevance, no consolidation, no learner edit |
| Proactivity | Learner opens the companion | Nothing prepares or suggests work |
| Guardrails | Strict schema, exact quotes, offered-ID-only, length bounds, fail closed, no learner-state writes | Strong; must be preserved |
| Evaluation | Contract qualification scripts on development | No multi-turn or trajectory evaluation, no pedagogy rubric |

The ports already exist for a read-only tool layer: `LearnedItemCatalog`, `DueConceptReader`,
`CompanionMemory`, the dictionary lookup of ADR-017, the example sentences of ADR-020 and
`ReviewStateRepository`. The LLM port (`StructuredTextModel.generate_structured`) offers
structured output only; no provider function-calling is wired, and the
[AI provider policy](../AI_PROVIDER_POLICY.md) records that structured-output
support is endpoint-specific.

Outside references (secondary sources, not re-verified against the originals): Anthropic's
"Building effective agents" separates workflows (code owns control flow) from agents (model
chooses the next step) and advises the simplest pattern that passes evaluation; current
always-on agents (OpenAI dots, Meta Muse, Grok Bot) combine memory in readable form,
scheduled or event triggers and approval by the user; guidance on prompt injection stresses
least privilege, separation of instructions and data, and approval for high-impact actions.
Evidence that AI tutors improve conversational fluency is thin; vocabulary and grammar
results are stronger. That supports keeping Evidence, scoring and scheduling in code.

## Decision

### 1. Autonomy levels (the contract between model and server)

| Level | The model may | Examples | Authority |
| --- | --- | --- | --- |
| A0 Converse | Produce a validated turn | today's `companion-turn-v1` | Server |
| A1 Read | Request a registered read-only tool, within a step budget | dictionary sense, due items, learner's own past errors | Server executes with the verified learner; result is data |
| A2 Propose | Write a *proposal* row the learner may accept or dismiss | plan item, review focus, memory note candidate | Learner accepts; server re-validates and performs the existing endpoint |
| A3 Act on companion-owned data | Nothing without consent | memory notes (already consented, ADR-018) | Consent and deterministic validators |
| Never | — | Attempt, Assessment, Evidence, ConceptMastery, LearnerSkillState, ReviewState, FSRS, completion, Concept or LearningObject creation | Only the existing assessment and content paths |

A proposal is never executed by the agent. Acceptance means the learner opens an existing
resource (practice session, review, companion conversation) through its normal endpoint,
which rechecks ownership and policy. There is no autonomous action tier above A3 in this
ADR.

### 2. Decision loop as a workflow with a model-chosen step

The loop is a structured-output workflow, not provider function calling, so it works with
every `LLMProvider` and keeps the strict-schema rules:

1. The server builds context (as in ADR-018 decision 4) and a tool catalogue listing only
   the tools allowed for the entry point and level.
2. The model returns one `AgentStep` (strict, extra fields forbidden): either
   `{action: "tool", tool: <enum>, args: <tool args model>}` or `{action: "respond", turn: <companion-turn-v1 output>}`.
3. The server validates the step. An unknown tool, invalid arguments, an ID not offered to
   this session, or a budget breach rejects the step. The final `respond` still passes the
   full existing turn validation (`_validate`).
4. A tool runs server-side. The user identity and language come from the signed ticket and
   verified `CurrentUser`; no tool accepts a user ID, language or table name from the model.
5. The observation is bounded in size, rendered inside a delimiter carrying a fresh
   per-request nonce, and labelled as data. Tool output that came from third-party text
   (dictionary glosses, transcript excerpts, memory quotes) is never treated as instructions.
6. The loop ends on `respond`, or when the budget is spent; then the server asks for a
   `respond` with no tools.

**Budget (initial, to be measured):** at most 3 tool calls per turn, 1 per turn for A1
learners at first, a total tool-time cap, and token caps. Budget breach, a tool failure or a
provider failure degrades to the A0 turn; it is never reported as learner failure and never
changes learner state. Loop traces carry tool names, counts, latency, token usage and outcome
category only; no prompts, transcripts or observations are logged.

### 3. Tool registry

A `ToolSpec` declares: name, strict argument model, result model, `level` (A1 read or A2
propose), per-session and per-turn call limits, and the owning port. Tools live in
`modules/learning/application/agent/`; they reach other modules only through
learning-owned `application/ports.py` Protocols wired in `bootstrap/wiring/`, and other
modules' values only through their `contracts.py` (ADR-015). No generic query, SQL, HTTP or
file tool exists.

Initial A1 tools (all read-only, own learner only):

| Tool | Returns | Notes |
| --- | --- | --- |
| `get_item_meaning` | Dictionary-grounded sense for an offered item (ADR-017), with provenance | Offered item IDs only |
| `get_due_items` | Up to N Concept IDs due now, with text and meaning | From `DueConceptReader` |
| `get_my_errors` | Recent recurring-error notes with their learner quotes | From consented memory; empty when memory is off |
| `get_example` | A stored ExampleSentence for an offered item with source and licence | ADR-020; no new generation inside the loop |
| `get_excerpt` | A bounded transcript excerpt of the owned video | Ownership rechecked, as `_excerpt` today |
| `get_progress_band` | Coarse buckets (new, shaky, steady) per offered item | Never raw scores or FSRS fields; the model must not infer grading |

A2 proposal tools write to a new learner-owned `companion_proposals` store (section 5):
`propose_plan_item`, `propose_review_focus`, `propose_memory_note`. They only accept offered
item IDs and server-known resource IDs.

Tools that are explicitly out of scope: web browsing, code execution, messaging,
account actions, anything that writes learner state, and any tool added by an external
agent toolchain (see [agent toolchain](../AGENT_TOOLCHAIN.md)).

### 4. Memory v2

Keep ADR-018 consent, retention (180 days, 200 notes), export and delete, and extend:

- **Tiers.** Working memory stays in the signed ticket; episodic memory is session summaries;
  semantic memory is interests, recurring errors and preferences. No raw audio or full
  transcripts.
- **Retrieval.** The `get_my_errors` tool and the opening context choose notes by recency,
  recurrence count and relevance to the offered items; the server, not the model, ranks them.
- **Consolidation.** A bounded job merges duplicate or stale notes and raises recurrence
  counts deterministically (validated quotes remain exact).
- **Learner control.** The memory page gains edit, and shows which notes the companion used.
- **Proposed notes** from the loop follow the same validators as `companion-memory-v1`.

### 5. Study plan and proposals

A learner-owned `v3.companion_plans` (a goal the learner picks, a plan window, status) and
`v3.companion_proposals` (kind, target resource reference, rationale in the support language,
status `open | accepted | dismissed | expired`, source model and prompt version). Both are
RLS own-row read and server-only write, with the same retention and delete rules as memory.

Plan composition is deterministic first: candidates come from due ReviewState, saved words
(ADR-020), words from recent videos and recurring errors; a policy orders them under a daily
time budget. The model only writes the short rationale and the conversation opener, in a
versioned prompt with a strict schema. The plan is generated on open (cached for the day);
accepting an item navigates to the existing resource. The product vision's planning role is
met without implementing the general `PlannerService.plan` (debt A15 stays open for the
learning-session planner and needs its own specification).

### 6. Proactivity (later, separately authorized)

Phase A needs no job: the plan and a suggestion card appear when the learner opens the app.
Scheduled preparation or notifications (Celery beat, push) change worker topology and
retry budgets and therefore need their own reliability task under the root rules. When built:
opt-in, quiet hours, at most one nudge a day, a per-learner token budget, idempotent
durable intents, and no content in the notification body that the learner has not allowed.

### 7. Evaluation as a release gate

Qualification extends beyond contract validity. Each phase ships with an offline harness
(scripts under `scripts/learning/`) that replays scripted learners (A1 English and Chinese,
with mistakes, silence, off-topic talk and injection attempts, including injection placed
inside a tool observation) and reports: schema validity, grounding of IDs and quotes, tool
selection correctness, budget adherence, degradation behaviour, correction exactness, a
pedagogy rubric (prompt before recast, one idea per question, Vietnamese support present),
latency and cost per session. An LLM judge may assist on development only, with human
spot checks, and never gates a learner-facing decision. Normal tests use fakes and never need
live credentials; live gates run on an authorized non-production environment with a cleanup
plan (AI provider policy). Qualification is per model and per task.

### 8. Persona and wellbeing

Persona, tone and avatar are versioned inputs to the prompt (Vietnamese companions, per the
brand direction), warm and not romantic. The companion does not use streak pressure,
guilt, or invented urgency; session and nudge limits protect against over-use. Memory
use is visible to the learner.

### 9. Voice

Voice stays as in ADR-018: turn-based first, realtime later. Realtime function calls use the
same `ToolSpec` registry and validators; spoken output that cannot be validated before it is
heard stays outside A1 until measured (ADR-018 decision 18).

## M1 S4 — recent practice in the conversation (2026-10-19)

Owner-approved as slice S4 of the M1 spec; code only, not deployed. Turn contract
`companion-turn-v3` (agent step `companion-agent-step-v3`) adds, for a video conversation, up to five
recent practice-log facts the server observed in that video (`<practice>`, delimited data, newest
first; a region line is named by its reference, s1, s2, ...). They are read on every turn, so practice
done during the conversation (an accepted Dictation suggestion) is seen; a failed read means none.
The model is told they are not grades and must not score them. Nothing is written by the companion.

## M1 S3 — study-region context and practice suggestion (2026-10-19)

Within this ADR's bounds (read-only context, proposals the learner accepts; nothing is written).
Owner-approved as slice S3 of the [M1 spec](../../product/M1_VIDEO_SESSION_SPEC.md); code only, not deployed.

- A video conversation uses the learner's saved study region (M1 S1 workspace) when one still
  matches the current transcript: its lines, marked s1, s2, ..., plus one neighbor line each side,
  go to the model as delimited data (`<video_part>`, at most 40 lines and 2,000 characters). Without
  a region the start of the video is used as before, now also delimited (`<excerpt>`). The server
  reads the region through a port; the client sends no region or segment.
- Offered items then come from the region's occurrences (else the video's), and are not ranked by
  ConceptMastery: M1 flows do not read mastery ([data authority](../DATA_AUTHORITY.md#m1-learning-flow-boundary)).
  Conversations without a region keep their previous item ranking.
- Turn contract `companion-turn-v2` (agent step `companion-agent-step-v2`) adds an optional
  `suggest_practice` (`dictation` or `shadowing`, a region line reference, a short reason). The server
  keeps it only for a line this conversation offered and returns it as `practice_suggestion` with the
  segment and times; any other suggestion is dropped and the turn is still shown. It adds no model call
  and does not depend on `COMPANION_AGENT_TOOLS`. The client opens the tool only when the learner
  chooses it; the companion never opens anything.
- The signed ticket carries the region's line references and times (not their text) so later turns
  do not re-read the transcript; Library ownership is still rechecked every turn.
- Not changed: the level policy (still the A1/HSK1 bands of ADR-018), memory, follow-ups, realtime
  (which receives the region text but no suggestions) and every learner-state rule.

## G4 — next steps when a conversation ends (2026-10-17)

Implemented in code and tests; migration `20261017120000_companion_follow_ups_adr021.sql` (one
service-role function, no table change) applied to the development project only, with the owner's
approval. Decisions, consistent with section 5 ("composition is deterministic first"):

- **Server-composed, not a model tool.** When a conversation ends (the companion closes it, the turn
  limit is reached, or the learner leaves) and the learner spoke, the server proposes at most two next
  steps: review the items due now in the learning language, then practise the video the conversation
  was about (only while it is still in the learner's Library and ready). Reasons are fixed Vietnamese
  templates, so ending a conversation adds no model call.
- **They join today's plan.** The learner's client sends its local date (`day`) with turns and finish;
  the proposals are appended to that day's existing plan by `v3.append_companion_proposals` (plan
  ownership checked and locked, the same kind and target never added twice, at most ten proposals per
  plan). If the learner has no plan for that day yet, nothing is added and no plan is composed. The
  closing turn and the finish response carry `follow_ups`; web and Flutter show them as "Gợi ý tiếp
  theo", and Home shows them in "Today's plan". Accept and dismiss use the G1 endpoints.
- **Cheap review count.** Review items due now are counted from review states and the Concepts'
  language (two reads), instead of the review-queue preview, so a companion turn does not build the
  review selection pipeline. It counts due items only, not new ones.
- **Failure never touches the conversation.** Any problem returns no follow-ups.

Live check (development, real wiring and RPC): on a test plan that already held review and practice
for the video, no duplicates were added; a new kind was appended at the next position and a repeat was
skipped; another learner could not append to the plan; no day or no plan meant no follow-ups. The test
plan was deleted afterwards; the owner's own plan was not touched.
Deployed 2026-10-17 as backend image `rev19` (commit `0c633ff`) on the cloud VM (health OK, routes
return 401 without a token, no errors in api or worker logs) and on Firebase Hosting.

## G3 — memory v2 (2026-10-16)

Implemented in code and tests; no migration (it uses existing columns). Decisions taken while building,
with the evidence:

- **Consolidation at write time, not a job.** The development database held four notes in total, so a
  scheduled consolidation job had nothing to work on, and a job would change worker topology, which
  needs its own reliability task. Instead `companion-memory-v2` shows the end-of-session call up to
  eight stored notes as references (`n1`, `n2`, ...); a proposal may say `same_as` a reference of the
  same kind, and the server then raises that note's `usage_count` and extends its expiry. A new note
  with the same kind and normalized text as a stored one is merged the same way. Only references the
  prompt offered, belonging to the learner and language, can be reinforced; never a session summary.
- **Ranking.** Within each kind, notes seen more often come first, then the newest.
- **Learner control.** `PATCH /learner/me/companion/memory/{id}` lets the learner correct a note's
  text (one line, at most 200 characters, control characters and angle brackets removed). Practised
  words are counted by the server and cannot be edited. The memory page shows "Noticed N times".
- **Transparency.** The opening turn carries `memory_used` (the notes the companion read), shown on
  web and in the app with a link to the memory page.
- **Not done.** Relevance of notes to the offered items (notes are in the support language, items in
  the learning language, so text overlap is not a useful signal); `propose_memory_note` during the
  conversation (the end-of-session call already proposes notes).

Live check (development, `gemini-3.5-flash-lite`, model only, no database): a conversation repeating a
stored interest and a stored mistake reinforced both by reference and kept a new interest as a new
note in two of two runs; a conversation with nothing repeated reinforced nothing in two of two runs.
Deployed 2026-10-16 as backend image `rev18` (commit `365f5d6`) on the cloud VM (health OK; the new
`PATCH` route is mounted and returns 401 without a token; no errors in api or worker logs) and on
Firebase Hosting; `COMPANION_AGENT_TOOLS` stays on.

## Amendment — G2 tool set (owner, 2026-10-16)

Before G2 the initial A1 tools were checked against the context the companion already receives:
offered items carry their meanings, consented memory notes (including recurring errors) are in the
prompt, and due Concepts outside the offered items cannot be named because the turn validator only
accepts offered IDs. `get_item_meaning`, `get_my_errors` and `get_due_items` would therefore add a
model call (about 1.7 s) without new information. The owner chose instead:

- **One tool, `lookup_word(word)`.** The word must be an exact span of this turn's transcript, at most
  three words (four Chinese characters), and not an offered item. The server searches the content
  dictionary (ADR-017; no translation call) and shows the model at most two entries with three senses
  each, between per-request nonce markers, with angle brackets removed from dictionary text.
- **Budget.** At most one lookup per learner turn; never on the opening turn. The turn after a lookup
  is the plain `companion-turn-v1` call with its usual validation and retry. An invalid step, a
  disallowed word, a provider failure or a lookup failure falls back to the plain turn; a failed
  lookup is answered without the entry and is never the learner's failure.
- **What the learner sees.** The turn carries `looked_up`: the dictionary entries (headword, senses,
  source and licence) as server data, not model text. Web shows the source as a link, the app as text.
- **Switch.** `COMPANION_AGENT_TOOLS` (default off). Trace gains `agent` (respond, lookup, fallback),
  `tool` and `tool_ms`, still without content. The eval gains `--tools` and two "asks meaning"
  scenarios.
- `get_item_meaning`, `get_due_items`, `get_my_errors`, `get_example`, `get_excerpt` and
  `get_progress_band` stay listed in section 3 as possible later tools, each needing evidence that it
  adds information the prompt does not already carry.
- **Spoken reply stays in the learning language.** After a lookup the model tended to put the
  support-language meaning or pinyin into the Chinese reply ("邻居是 hàng xóm"), which the
  learning-language voice then speaks. The turn after a lookup therefore also rejects accented Latin
  letters in `reply` (`reply_in_learning_script`), with the usual retry; the meaning goes in
  `reply_support`.

G2 status (2026-10-16): implemented in code and tests, flag off everywhere, not deployed. Live eval on
development from a developer machine, `gemini-3.5-flash-lite`, text lines, 15 scenarios each:

| | Tools off | Tools on |
| --- | --- | --- |
| Calls / failed / hard findings | 64 / 0 / 0 | 64 / 0 / 0 |
| Agent steps | — | 32 answered directly, 2 lookups (both in the "asks meaning" scenarios, none elsewhere) |
| Turn p50 / p95 | 1.71 s / 2.75 s | 1.79 s / 2.55 s |
| Tokens per session (in / out) | 5,006 / 868 | 5,492 / 922 (the tool instructions ride on every turn) |
| Dictionary read | — | 160–237 ms |

After the reply-language rule, six more runs of the two "asks meaning" scenarios had no finding; a
lookup turn took 2.6–5.1 s (one to two extra model calls).

Deployed 2026-10-16 as backend image `rev17` (commit `e93baff`) with the flag off, and on Firebase
Hosting. Eval from the GCP VM with the lookup enabled only inside a throw-away container: 15 sessions,
64 calls, 0 failed, 0 hard findings, 4 soft (three over the length guidance, one double question);
32 direct answers and 2 lookups (the "asks meaning" scenarios); whole call p50 1.70 s, p95 2.53 s,
slowest 2.88 s; dictionary read 112–170 ms. (`model_retries` counts the extra call after a lookup.)
`COMPANION_AGENT_TOOLS=true` was set in the cloud VM's development environment on 2026-10-16 with the
owner's approval (api recreated; health OK, no errors in the api log). Lesson from that change: append
to a runtime env file in a way that does not depend on a trailing newline, because the first attempt
joined the new line onto `AZURE_SPEECH_REGION` and stopped settings from loading until it was split.

## Preconditions

Not blockers for design, blockers for exposure beyond the owner: O03 (qualify a funded model
per workload), O08 (readiness, correlation IDs, a limiter shared across replicas; the
companion limiter is process-local), O12 (fair-use budgets), O07 (sign-up gating), the
privacy notice contact and legal review (ADR-018), and a cost measurement of the multi-step
turn.

## Consequences

- Latency rises with each tool step; A1 learners keep the one-step budget and a "thinking"
  state, and the A0 path remains the fallback.
- New tables, RLS and migrations (proposals, plans) need a separate authorized migration task
  on the development project.
- New prompts (`companion-agent-step-v1`, `companion-plan-v1`) need versions and contract
  tests in `learning`.
- The model chooses tools but never owns identity, scope or state: a wrong or injected tool
  request can at worst fetch the learner's own offered data or create a dismissible proposal.
- More moving parts to qualify; the harness is part of the cost, not an option.
- Reversal: disable the tool registry (A0 remains), drop proposals and plans with a forward
  migration and learner notice.

## Not decided here

- Evidence from spoken or conversational use (P4) and its replacement of ADR-014 section 1.
- Realtime voice provider and cost.
- Notification channels and the proactive job topology.
- Agent personas beyond the brand direction, and additional languages.
- Any use of an external agent runtime or toolchain.

See [ADR-018](018-voice-companion-conversation.md), [ADR-017](017-dictionary-grounded-meanings.md),
[ADR-020](020-known-and-saved-words.md), [architecture](../ARCHITECTURE.md),
[data authority](../DATA_AUTHORITY.md), [scaling strategy](../SCALING_STRATEGY.md) and the
[product vision](../../product/PRODUCT_VISION.md).
