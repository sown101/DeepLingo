// Shared live M1 proof. Uses learner UI only; no authority-state seeding.
import { chromium } from "playwright";
import { existsSync, readFileSync, mkdirSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { randomUUID } from "node:crypto";
import { receipt, captureRuntime } from "./m1_smoke_evidence.mjs";
import { performance } from "node:perf_hooks";

const COMPANION_UTTERANCE_MS = 1500; // the product ignores utterances shorter than 400 ms

// Chromium flags that make getUserMedia answer with a fake device (no prompt). A live run needs real
// speech: E2E_COMPANION_AUDIO names a WAV played as the microphone. Without it only the beep device exists.
export function browserLaunchOptions(env = process.env) {
  const args = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"];
  if (env.E2E_COMPANION_AUDIO) args.push(`--use-file-for-fake-audio-capture=${resolve(env.E2E_COMPANION_AUDIO)}`);
  return { headless: true, args };
}

// Source-traced provider paths of workspace(). This is an inventory, not enforcement.
// The occurrence Concept sheet/save and Quick review MCQ are deterministic/read-only-content paths;
// free-span lookup and dictionary search with translation are different actions, not driven here.
export const AI_CAPABLE_OPERATIONS = [
  { step: "library import (POST /learner/me/library/videos)",
    via: "LearnerLibraryService.import_video -> prepare_video + admit_video_content_work; a non-ready video can schedule transcript/preparation work",
    source: "backend/app/modules/content/application/library.py:84" },
  { step: "study part admission (PUT .../workspace/region)",
    via: "VideoWorkspaceService.save_region -> _admit -> region preparation worker; a matching prepared region is reused",
    source: "backend/app/modules/content/application/workspace.py:201" },
  { step: "Shadowing (POST .../shadowing/assessments)",
    via: "ShadowingPracticeService.assess -> configured AzurePronunciationAssessor.assess after ownership/VAD; non-evidential practice",
    source: "backend/app/modules/learning/application/shadowing.py" },
  { step: "Companion opening (POST /learner/me/companion/sessions)",
    via: "CompanionService.start -> _model_turn -> _turn_attempts, then optional Azure TTS; no speech transcription on opening",
    source: "backend/app/modules/learning/application/companion.py:197" },
  { step: "Companion learner turn and leaving (POST .../companion/turns, .../companion/finish)",
    via: "turn -> speech transcription -> model/optional dictionary step -> optional TTS; closing or finish can propose memory only with consent",
    source: "backend/app/modules/learning/application/companion.py:229" },
];

// Live runs that can trigger the operations above stay blocked until a limit that covers the real call
// path (web -> API -> worker -> provider) exists for this candidate. The evidence is a JSON file.
export function assertAiLimitCovers(env = process.env) {
  const file = env.E2E_AI_LIMIT_EVIDENCE;
  const blocked = (why) => { throw new Error(`live_blocked: ${why}`); };
  if (!file) blocked("no AI limit evidence covering the web/API/worker call path (E2E_AI_LIMIT_EVIDENCE)");
  let evidence;
  try { evidence = JSON.parse(readFileSync(file, "utf8")); } catch { blocked("AI limit evidence unreadable"); }
  const need = ["api", "worker", "companion_provider"];
  if (evidence.candidate !== env.E2E_RELEASE_ID || !Array.isArray(evidence.covers) || need.some((p) => !evidence.covers.includes(p)))
    blocked(`AI limit evidence must name this candidate and cover ${need.join(", ")}`);
}

export function latencyStats(values, targetMs, minSamples = 20) {
  if (values.some((v) => !Number.isFinite(v) || v < 0)) throw new Error("Invalid latency sample");
  const sorted = [...values].sort((a, b) => a - b);
  const p95 = sorted.length >= minSamples ? sorted[Math.ceil(sorted.length * .95) - 1] : null;
  return { n: sorted.length, required_samples: minSamples, target_ms: targetMs, p95_ms: p95,
    max_ms: sorted.length ? sorted.at(-1) : null, target_met: p95 === null ? null : p95 <= targetMs };
}

export async function signIn(page, base, learner) {
  await page.goto(base + "/signin");
  await page.fill("#email", learner.email);
  await page.fill("#password", learner.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForURL(/\/(onboarding|home)$/);
  if (new URL(page.url()).pathname === "/onboarding") {
    await page.selectOption("#learning", process.env.E2E_LANGUAGE ?? "en");
    await page.selectOption("#support", "vi");
    await page.getByRole("button", { name: "Start learning" }).click();
  }
  await page.waitForURL("**/home");
  await page.getByRole("heading", { name: "Home", level: 1 }).waitFor();
  if (await page.getByRole("link", { name: "Open Review", exact: true }).count())
    throw new Error("Home is running the retired Review entry");
}

export async function verifyProductHome(page, base) {
  // Observe the application's reads; this proof never seeds learner state or accepts suggestions.
  const projections = Promise.all(["plan", "activity-calendar", "words"].map(async (name) => {
    const response = await page.waitForResponse(r => r.request().method() === "GET" &&
      new URL(r.url()).pathname.endsWith("/learner/me/" + name));
    if (!response.ok()) throw new Error("Home projection unavailable: " + name);
    if (!/^Bearer\s+\S+$/i.test(response.request().headers().authorization ?? ""))
      throw new Error("Home projection request was not authenticated");
    const body = await response.json();
    if (!Array.isArray(body?.[name === "plan" ? "items" : name === "words" ? "words" : "days"]))
      throw new Error("Invalid Home projection: " + name);
    return body;
  }));
  projections.catch(() => {}); // Navigation failure must not leave rejected response waiters unhandled.
  await page.goto(base + "/home");
  await page.getByRole("heading", { name: "Home", level: 1 }).waitFor();
  const [plan, calendar, words] = await projections;
  await page.getByRole("heading", { name: "This week", level: 2, exact: true }).waitFor();
  await page.getByRole("heading", { name: "Words in practice", level: 2, exact: true }).waitFor();
  await page.waitForFunction(() => {
    const home = document.querySelector(".home-screen");
    return home?.getAttribute("aria-busy") === "false" && !home.querySelector(".home-skeleton");
  });
  const matches = await page.evaluate(({ plan, calendar, words }) => {
    const home = document.querySelector(".home-screen");
    const open = plan.items.filter(item => item.status === "open");
    const featured = open.find(item => item.kind === "video_practice");
    const labels = { review: "Review", video_practice: "Watch a video", my_words: "My words", add_video: "Add a video" };
    const label = item => item.kind === "conversation"
      ? item.companion_entry === "home" ? "Talk about a topic" : "Talk with your companion" : labels[item.kind];
    const expectedSuggestions = open.filter(item => item !== featured).map(item => "Start: " + label(item));
    const actualSuggestions = [...home.querySelectorAll(".home-suggestion-open")].map(el => el.getAttribute("aria-label"));
    const monday = new Date();
    monday.setHours(12, 0, 0, 0);
    monday.setDate(monday.getDate() - (monday.getDay() + 6) % 7);
    const dates = new Set(Array.from({ length: 7 }, (_, index) => {
      const date = new Date(monday); date.setDate(date.getDate() + index);
      return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
    }));
    const attempts = calendar.days.filter(day => dates.has(day.date)).reduce((sum, day) => sum + day.attempts, 0);
    const expectedWords = words.words.filter(word => word.saved && word.status === "active").slice(0, 3).map(word => word.text.trim());
    const actualWords = [...home.querySelectorAll(".home-word-chips a")].map(el => el.textContent.trim());
    return home.querySelectorAll(".home-evidence-card").length === 2 &&
      home.querySelectorAll(".home-week-bar").length === 7 &&
      home.querySelector('.home-evidence-card[aria-label="This week"] .home-evidence-note')?.textContent.trim() === `${attempts} practice attempts this week.` &&
      JSON.stringify(actualWords) === JSON.stringify(expectedWords) &&
      JSON.stringify(actualSuggestions) === JSON.stringify(expectedSuggestions) &&
      Boolean(home.querySelector(".home-empty")) === (open.length === 0) &&
      home.querySelectorAll(".home-featured").length === (featured ? 1 : 0) &&
      (!featured || home.querySelector(".home-featured h2")?.textContent.trim() === (featured.video_title || label(featured)));
  }, { plan, calendar, words });
  // Keep learner words, video titles and projection payloads out of failure logs.
  if (!matches) throw new Error("Home does not match server projections");
}

async function waitForQuestion(page, body) {
  const question = body.current_activity?.activity?.execution?.question;
  if (typeof question !== "string") throw new Error("Missing ready question");
  // The previous question may still be painted after the next HTTP response.
  // Wait for the expected text AND reset selection, not merely an existing radio.
  await page.waitForFunction((expected) => {
    const heading = document.querySelector(".activity-question");
    const first = document.querySelector('[role="radio"]');
    return heading?.textContent?.trim() === expected.trim() &&
      first?.getAttribute("aria-checked") === "false" && !first.hasAttribute("disabled");
  }, question);
}

export async function quickReview(page, { strict = false, onStep = () => {} } = {}) {
  // Review is a study mode of a word set (2026-11-05): Notebook -> All words -> Learn opens it.
  await page.getByRole("link", { name: "Notebook", exact: true }).first().click();
  await page.getByRole("link", { name: /^All words/ }).click();
  const started = performance.now();
  const firstResponse = page.waitForResponse((r) => /\/quick-review\/sessions\/[^/]+\/next$/.test(new URL(r.url()).pathname));
  await page.getByRole("navigation", { name: "Study modes" }).getByRole("link", { name: /^Learn/ }).click();
  const first = await firstResponse;
  if (!first.ok()) throw new Error("Quick review first next failed");
  const firstBody = await first.json();
  if (firstBody.status === "completed") throw new Error("No question: cannot prove the Quick review path");
  const sessionId = firstBody.session_id;
  const activityCount = firstBody.activity_count;
  const mcqs = [];
  let current = firstBody;
  if (strict && (!Number.isInteger(activityCount) || activityCount < 1 || activityCount > 20 || firstBody.completed_count !== 0))
    throw new Error("Unexpected initial Quick review batch");
  await waitForQuestion(page, firstBody);
  const firstMs = performance.now() - started;
  const nextMs = [];
  let answered = 0;
  for (; answered < 20;) {
    const activity = current.current_activity?.activity;
    const step = "mcq-" + String(answered + 1).padStart(3, "0");
    if (strict && (activity?.activity_type !== "mcq" || !activity?.session_activity_id))
      throw new Error("Expected stored MCQ activity");
    onStep(step + "-open", { session_id: sessionId, activity_id: activity?.session_activity_id });
    const graded = strict ? page.waitForResponse((r) => r.request().method() === "POST" &&
      new URL(r.url()).pathname.endsWith("/session-activities/" + activity.session_activity_id + "/answer")) : null;
    // A failed UI action can leave a waiter unused; handle rejection while retaining
    // the original promise so an awaited failure still stops the run.
    graded?.catch(() => {});
    // Deliberately choose a visible option; never inspect the hidden answer key.
    await page.getByRole("radio").first().check();
    await page.getByRole("button", { name: "Check", exact: true }).click();
    if (strict) {
      const response = await graded;
      const feedback = await response.json();
      const submissionId = response.request().postDataJSON()?.submission_id;
      if (!response.ok() || !submissionId || !["correct", "incorrect"].includes(feedback.outcome))
        throw new Error("The server did not grade this answer");
      const record = { activity_id: activity.session_activity_id, submission_id: submissionId, outcome: feedback.outcome };
      mcqs.push(record);
      onStep(step + "-answered", record);
    }
    const nextButton = page.getByRole("button", { name: "Continue", exact: true });
    await nextButton.waitFor();
    answered++;
    const nextResponse = page.waitForResponse((r) => /\/quick-review\/sessions\/[^/]+\/next$/.test(new URL(r.url()).pathname));
    const clicked = performance.now();
    await nextButton.click();
    const response = await nextResponse;
    if (!response.ok()) throw new Error("Quick review next failed");
    const data = await response.json();
    if (strict && (data.session_id !== sessionId || data.activity_count !== activityCount || data.completed_count !== answered))
      throw new Error("Server batch identity or counts changed");
    if (data.status === "completed") {
      if (strict && answered !== activityCount) throw new Error("Server completed an inconsistent batch");
      onStep("server-completed", { session_id: sessionId, activity_count: activityCount, completed_count: data.completed_count });
      await page.getByRole("heading", { name: "Quick review done", exact: true }).waitFor();
      return { answered, server_completed: true, session_id: sessionId, activity_count: activityCount, mcqs,
        completed_count: data.completed_count, first_question_ms: firstMs, next_question_ms: nextMs };
    }
    current = data;
    await waitForQuestion(page, data);
    nextMs.push(performance.now() - clicked);
  }
  throw new Error("Server did not complete Quick review within its 20-question bound");
}

export async function workspace(page, videoUrl, { tool = process.env.E2E_PRACTICE_TOOL ?? "dictation" } = {}) {
  if (!videoUrl) throw new Error("E2E_VIDEO_URL must name the approved prepared video");
  if (!["dictation", "companion", "shadowing", "questions", "all"].includes(tool))
    throw new Error("Unsupported M1 practice tool");
  // The Library was folded into Home (2026-11-05): the link form and the video list are there.
  await page.getByRole("link", { name: "Home", exact: true }).first().click();
  await page.getByLabel("Paste a YouTube link").fill(videoUrl);
  const imported = page.waitForResponse((r) => r.request().method() === "POST" &&
    new URL(r.url()).pathname.endsWith("/learner/me/library/videos"));
  await page.getByRole("button", { name: "Add", exact: true }).click();
  const importResponse = await imported;
  if (!importResponse.ok()) throw new Error("Video import failed");
  const libraryId = (await importResponse.json()).item?.library_item_id;
  if (!/^[0-9a-f-]{36}$/i.test(libraryId ?? "")) throw new Error("Missing imported Library identity");
  const open = page.locator('a[href="/library/videos/' + libraryId + '/watch"]');
  // The run package must select an already prepared video/part. Import or admission
  // can schedule AI work; do not run this gate without the approved runtime budget.
  await open.waitFor({ timeout: 120000 });
  await open.click();
  await page.waitForURL("**/watch");
  await page.locator(".transcript-row").first().waitFor();
  const index = Number(process.env.E2E_SEGMENT_INDEX ?? "0");
  if (!Number.isInteger(index) || index < 0) throw new Error("Invalid E2E_SEGMENT_INDEX");
  await page.getByRole("button", { name: /^(Choose|Change) part$/ }).click();
  const sentence = page.locator(".transcript-row").nth(index);
  await sentence.click();
  const admission = page.waitForResponse((r) => r.request().method() === "PUT" && new URL(r.url()).pathname.endsWith("/workspace/region"));
  await sentence.click();
  const saved = await admission;
  if (!saved.ok()) throw new Error("Study part admission failed");
  const selected = await saved.json();
  if (!selected.region) throw new Error("Server did not save the study part");
  await page.getByRole("button", { name: "Change part", exact: true }).waitFor();
  // Save up to three real, visible words through the normal learner action.
  const words = page.locator(".occurrence");
  await words.first().waitFor({ timeout: 120000 });
  let savedWords = 0;
  for (let i = 0; i < Math.min(await words.count(), 3); i++) {
    await words.nth(i).click();
    const sheet = page.getByRole("dialog", { name: "Concept", exact: true });
    await sheet.waitFor();
    const add = sheet.getByRole("button", { name: "Add to my words", exact: true });
    if (await add.count()) {
      await add.click();
      await sheet.getByRole("button", { name: /^(Saved to my words|Already known)$/ }).waitFor();
      savedWords++;
    }
    await sheet.getByRole("button", { name: "Close", exact: true }).click();
  }
  if (!savedWords) throw new Error("No dictionary-backed word was saved for Quick review");
  const tools = tool === "all" ? ["dictation", "shadowing", "questions", "companion"] : [tool];
  for (const activeTool of tools) {
    if (activeTool === "companion") {
      // Same requests the product client sends (companionApi.ts): open the conversation, then one real
      // learner turn. Opening alone records nothing, so the summary below must see a turn.
      await page.getByRole("button", { name: "Open agent", exact: true }).click();
      await page.getByLabel("More conversation tools", { exact: true }).click();
      await page.getByRole("button", { name: "Use recorded turns", exact: true }).click();
      const opened = page.waitForResponse((r) => r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith("/learner/me/companion/sessions"));
      await page.getByRole("button", { name: "Start talking", exact: true }).click();
      const openResponse = await opened;
      if (!openResponse.ok()) throw new Error("Companion session did not open");
      const opening = await openResponse.json();
      if (typeof opening.session_ticket !== "string" || opening.finished !== false)
        throw new Error("Companion opening has no running session");
      const speak = page.getByRole("button", { name: "Tap to speak", exact: true });
      await speak.waitFor();
      const turned = page.waitForResponse((r) => r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith("/learner/me/companion/turns"));
      await speak.click();
      const send = page.getByRole("button", { name: /^Tap to send/ });
      await send.waitFor();
      await page.waitForTimeout(COMPANION_UTTERANCE_MS);
      await send.click();
      const turnResponse = await turned;
      if (!turnResponse.ok()) throw new Error("Companion turn failed");
      const turn = await turnResponse.json();
      if (typeof turn.learner_transcript !== "string" || !turn.learner_transcript.trim() || !(turn.turn >= 1))
        throw new Error("Server did not record a learner turn");
      await page.locator(".bubble.learner").first().waitFor();
      const finished = page.waitForResponse((r) => r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith("/learner/me/companion/finish"));
      await page.getByRole("button", { name: "End conversation", exact: true }).click();
      if (!(await finished).ok()) throw new Error("Companion finish did not complete");
      await page.getByRole("button", { name: "Close agent", exact: true }).click();
    } else if (activeTool === "shadowing") {
      await page.getByRole("tab", { name: "Shadowing", exact: true }).click();
      const scored = page.waitForResponse((r) => r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith("/shadowing/assessments"));
      await page.getByRole("button", { name: "Record", exact: true }).click();
      await page.waitForTimeout(COMPANION_UTTERANCE_MS);
      await page.getByRole("button", { name: /^Stop \u00b7/ }).click();
      if (!(await scored).ok()) throw new Error("Shadowing assessment failed");
      await page.locator(".shadowing-result").waitFor();
    } else if (activeTool === "questions") {
      await page.getByRole("tab", { name: "Questions", exact: true }).click();
      const option = page.locator(".question-card").first().getByRole("button").first();
      await option.waitFor();
      const checked = page.waitForResponse((r) => r.request().method() === "POST" &&
        /\/region-questions\/[^/]+\/answer$/.test(new URL(r.url()).pathname));
      await option.click();
      if (!(await checked).ok()) throw new Error("Region question answer failed");
      await page.locator(".question-result").first().waitFor();
    } else {
      await page.getByRole("tab", { name: "Dictation", exact: true }).click();
      await page.getByRole("button", { name: "Hard \u00b7 type it", exact: true }).click();
      await page.getByRole("button", { name: "Start dictation", exact: true }).click();
      await page.getByLabel("Type what you hear").fill("Synthetic practice response");
      const logged = page.waitForResponse((r) => r.request().method() === "POST" && new URL(r.url()).pathname.includes("/practice-events"));
      await page.getByRole("button", { name: "Check", exact: true }).click();
      if (!(await logged).ok()) throw new Error("Server did not record Dictation practice");
    }
  }
  await page.getByRole("tab", { name: "Transcript", exact: true }).click();
  const summaryResponse = page.waitForResponse((r) => r.request().method() === "POST" && new URL(r.url()).pathname.endsWith("/session-summary"));
  await page.locator(".region-bar").getByRole("button", { name: "Finish", exact: true }).click();
  const response = await summaryResponse;
  if (!response.ok()) throw new Error("Session summary failed");
  const summary = await response.json();
  const dictationSentences = summary.dictation_sentences ?? 0;
  const companionTurns = summary.companion_turns ?? 0;
  // The tool that was driven must be what the server counted; the other tool cannot stand in for it.
  const counts = { companion: companionTurns, dictation: dictationSentences,
    shadowing: summary.shadowing_sentences ?? 0, questions: summary.questions_answered ?? 0 };
  if (summary.completed !== true || tools.some((kind) => counts[kind] < 1))
    throw new Error("Server did not confirm a completed practice session");
  await page.locator(".session-summary").waitFor();
  return {
    server_completed: true,
    dictation_sentences: dictationSentences,
    companion_turns: companionTurns,
    shadowing_sentences: summary.shadowing_sentences ?? 0,
    questions_answered: summary.questions_answered ?? 0,
    practice_tool: tool,
    practice_tools: tools,
    companion_finish_confirmed: tools.includes("companion"),
    saved_words: savedWords,
    selected_segment_count: selected.region.segment_count,
  };
}

export async function runHarness({ reviewOnly = false, tool = process.env.E2E_PRACTICE_TOOL ?? "dictation" } = {}) {
  const statePath = process.argv[2] && resolve(process.argv[2]);
  const out = process.env.E2E_REPORT && resolve(process.env.E2E_REPORT);
  const base = process.env.E2E_WEB_ORIGIN;
  const candidate = process.env.E2E_RELEASE_ID;
  if (!statePath || !out || !base || !candidate) throw new Error("State path, E2E_WEB_ORIGIN, E2E_RELEASE_ID and E2E_REPORT are required");
  const origin = new URL(base);
  if (!["http:", "https:"].includes(origin.protocol) || origin.pathname !== "/" || origin.username || origin.password)
    throw new Error("E2E_WEB_ORIGIN must be an HTTP(S) origin");
  const learner = JSON.parse(readFileSync(statePath, "utf8"));
  if (learner.run !== "WEB_PRODUCT_V1_E2E" || !learner.email || !learner.password)
    throw new Error("Use a disposable learner from e2e_learner.py");
  const python = process.env.DEEPLINGO_E2E_PYTHON ?? "python";
  const backend = fileURLToPath(new URL("../../backend", import.meta.url));
  mkdirSync(dirname(out), { recursive: true });
  if (existsSync(out)) throw new Error("Report already exists");
  const evidenceDir = out + ".evidence";
  mkdirSync(evidenceDir); // refuse reuse, even after interruption
  const buildConfig = JSON.parse(readFileSync(new URL("../release/build-record.json", import.meta.url), "utf8")).config.values;
  const runtimeConfig = { web_origin: base, api_base: buildConfig.VITE_API_BASE_URL,
    supabase_url: buildConfig.VITE_SUPABASE_URL, backend_runtime_inspect: process.env.E2E_BACKEND_RUNTIME_INSPECT,
    backend_observed_at: process.env.E2E_BACKEND_OBSERVED_AT, state_path: statePath };
  const report = {
    gate: "M1",
    run_id: randomUUID(),
    candidate,
    web_origin: origin.origin,
    language: process.env.E2E_LANGUAGE ?? "en",
    condition: process.env.E2E_CONDITION ?? "cold", // only "cold" is supported: fresh browser process, empty cache/storage
    functional: "not_proven",
    cleanup: "not_started",
    review_only: reviewOnly,
    started_at: new Date().toISOString(),
    observations: {},
  };
  runtimeConfig.run_id = report.run_id;
  receipt(resolve(evidenceDir, "run.json"), { ...runtimeConfig, candidate });
  const configPath = resolve(evidenceDir, "cleanup-config.json");
  receipt(configPath, runtimeConfig);
  let browser;
  let stage = "launch";
  try {
    stage = "development_project_guard";
    const guard = spawnSync(python, ["-m", "scripts.learning.quick_review_smoke", "check",
      "--config", configPath, "--run-dir", evidenceDir], { cwd: backend, encoding: "utf8", windowsHide: true });
    if (guard.status !== 0) throw new Error("Development/project preflight refused");
    stage = "runtime_identity";
    report.runtime = await captureRuntime(runtimeConfig);
    if (report.runtime.web.candidate !== candidate) throw new Error("Candidate identity mismatch");
    receipt(resolve(evidenceDir, "runtime.json"), report.runtime);
    stage = "ai_limit_gate";
    assertAiLimitCovers();
    stage = "launch";
    if (report.condition !== "cold") throw new Error("Unsupported condition");
    if (!reviewOnly && ["companion", "all"].includes(tool) && !process.env.E2E_COMPANION_AUDIO)
      throw new Error("Companion needs E2E_COMPANION_AUDIO (real speech as the microphone)");
    browser = await chromium.launch(browserLaunchOptions());
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    page.setDefaultTimeout(45000);
    const pageErrors = [];
    page.on("pageerror", () => pageErrors.push("browser_page_error"));
    stage = "sign_in";
    await signIn(page, base, learner);
    stage = "workspace";
    if (!reviewOnly) report.observations.workspace = await workspace(page, process.env.E2E_VIDEO_URL, { tool });
    stage = "quick_review";
    report.observations.quick_review = await quickReview(page, { strict: true });
    report.latency = { first: latencyStats([report.observations.quick_review.first_question_ms], 1000),
      next: latencyStats(report.observations.quick_review.next_question_ms, 300) };
    if (pageErrors.length) throw new Error("Browser page errors occurred");
    // Use a fresh, unauthenticated context to prove the route guard.
    stage = "signed_out_guard";
    const signedOut = await browser.newContext();
    const guest = await signedOut.newPage();
    await guest.goto(base + "/home");
    await guest.waitForURL("**/signin**");
    await signedOut.close();
    report.functional = "passed";
  } catch (error) {
    report.functional = "failed";
    // No credentials, page text, responses or raw network errors in the report.
    report.failed_stage = stage;
    report.error_type = error?.constructor?.name ?? "Error";
    if (stage === "ai_limit_gate") report.live_blocked = true;
  } finally {
    try { await browser?.close(); }
    catch { report.browser_close = "failed"; report.functional = "failed"; }
    receipt(resolve(evidenceDir, "functional-before-cleanup.json"), report);
    const cleanup = spawnSync(python, ["-m", "scripts.learning.quick_review_smoke", "cleanup-web",
      "--config", configPath, "--run-dir", evidenceDir, "--allow-dev-write"],
      { cwd: backend, encoding: "utf8", windowsHide: true });
    report.cleanup = cleanup.status === 0 ? "passed" : "failed";
    report.finished_at = new Date().toISOString();
    receipt(out, report);
    console.log(JSON.stringify({ functional: report.functional, cleanup: report.cleanup, report: out }));
  }
  return report.functional === "passed" && report.cleanup === "passed" ? 0 : 1;
}
