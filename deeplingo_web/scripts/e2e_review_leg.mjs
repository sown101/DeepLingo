// WEB-7R ” Review runtime proof through the REAL React app.
// Real Supabase Auth/JWT, real FastAPI dev backend, hosted dev Supabase.
// The learner's review items were created by REAL practice via real APIs
// (prep_review_ui_learner.py); no learner authority is seeded manually.
//
// Usage: node scripts/e2e_review_leg.mjs <state-json-path>
import { chromium } from "playwright";
import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as sleep } from "node:timers/promises";

// Resolved once against this process's CWD so later cleanup spawns (which
// use their own cwd) always see the same absolute state file.
const statePath = process.argv[2] ? resolve(process.argv[2]) : undefined;
if (!statePath) {
  console.error("usage: node scripts/e2e_review_leg.mjs <state-json-path>");
  process.exit(1);
}
const learner = JSON.parse(readFileSync(statePath, "utf-8"));
const BASE = "http://localhost:5173";

// Disposes the disposable learner via the guarded helper on success AND
// failure unless DEEPLINGO_E2E_KEEP_LEARNER=1 (debugging only). Never
// touches shared/global content (videos, concepts, learning objects).
// The helper resolves repository paths itself, so cleanup is independent of
// this process's working directory.
function cleanupLearner() {
  if (process.env.DEEPLINGO_E2E_KEEP_LEARNER === "1") {
    console.log(`[cleanup] skipped (DEEPLINGO_E2E_KEEP_LEARNER=1); learner state kept at ${statePath}`);
    return "skipped";
  }
  const python = process.env.DEEPLINGO_E2E_PYTHON ?? "python";
  const helper = fileURLToPath(new URL("./e2e_learner.py", import.meta.url));
  const result = spawnSync(python, [helper, "cleanup", statePath], {
    stdio: "inherit",
    env: { ...process.env, ALLOW_TEST_SEEDING: "true" },
    cwd: fileURLToPath(new URL("../", import.meta.url)),
  });
  if (result.status !== 0) {
    console.error("[cleanup] FAILED ” disposable learner may remain; inspect the state file");
    return "failed";
  }
  return "clean";
}

const results = [];
function record(step, status, detail = "") {
  results.push({ step, status, detail });
  console.log(`[${status}] ${step}${detail ? " ” " + detail : ""}`);
}

const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
page.setDefaultTimeout(20_000);

try {
  // 1. Sign in (profile complete -> /onboarding -> auto redirect /home)
  await page.goto(`${BASE}/signin`);
  await page.fill("#email", learner.email);
  await page.fill("#password", learner.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForURL("**/home", { timeout: 30_000 });
  await page.getByRole("heading", { name: "Home", level: 1 }).waitFor();
  record("sign-in", "PASS");

  // 2. Open Review via Home CTA
  await page.getByRole("link", { name: "Open Review" }).click();
  await page.waitForURL("**/review");

  // 3. Wait for the server-driven review availability (items due ~1 min
  // after the practice assessments). Each cycle waits for a definitive UI
  // state before reloading, so the SPA has time to boot and query.
  let started = false;
  for (let i = 0; i < 30 && !started; i++) {
    const outcome = await Promise.race([
      page.getByRole("button", { name: "Start review" }).waitFor({ timeout: 15_000 }).then(() => "available"),
      page.locator("#cloze-answer").waitFor({ timeout: 15_000 }).then(() => "active"),
      page.locator(".option").first().waitFor({ timeout: 15_000 }).then(() => "active"),
      page.getByText("No review is due").waitFor({ timeout: 15_000 }).then(() => "nothing_due"),
    ]).catch(() => "timeout");
    if (outcome === "available" || outcome === "active") {
      started = true;
      break;
    }
    await page.reload();
  }
  if (!started) throw new Error("Review never became available on the server");
  record("review-available", "PASS", "server-driven availability");

  const startButton = page.getByRole("button", { name: "Start review" });
  if (await startButton.count()) await startButton.click();

  // 4. Complete the review activities through the shared renderers
  const trace = [];
  let completed = false;
  const activityDeadline = Date.now() + 240_000; while (Date.now() < activityDeadline && !completed) {
    if (await page.getByText("Review complete").count()) {
      completed = true;
      break;
    }
    const cloze = page.locator("#cloze-answer");
    const dictation = page.locator("#dictation-answer");
    const mcq = page.locator(".option");
    if (await cloze.count()) {
      const label = await page.locator(".cloze-text").first().textContent();
      trace.push({ phase: "materialized", activity: "cloze", cloze_text: label?.slice(0, 80) });
      await cloze.fill("elephants");
      trace.push({ phase: "learner-response", activity: "cloze", submitted: "elephants" });
      await page.getByRole("button", { name: /Check/ }).click();
    } else if (await dictation.count()) {
      trace.push({ phase: "materialized", activity: "dictation", prompt: "Type what you hear." });
      await dictation.fill("me at the zoo");
      trace.push({ phase: "learner-response", activity: "dictation", submitted: "text only" });
      await page.getByRole("button", { name: /Check/ }).click();
    } else if (await mcq.count()) {
      const question = await page.locator(".activity-question").first().textContent();
      trace.push({ phase: "materialized", activity: "mcq", question: question?.slice(0, 80) });
      await mcq.first().click();
      trace.push({ phase: "learner-response", activity: "mcq", submitted: "selected_option" });
      await page.getByRole("button", { name: /Check/ }).click();
    } else if (await page.getByText("Review item unavailable").count()) {
      throw new Error("Review activity materialization failed server-side (reservation retained for retry by the server)");
    } else {
      const cont = page.getByRole("button", { name: "Continue" });
      if (await cont.count()) await cont.click();
    }
    await sleep(2_000);
    const cont = page.getByRole("button", { name: "Continue" });
    if (await cont.count()) {
      const fb = await page.locator(".feedback, .feedback-card h2").first().textContent().catch(() => null);
      trace.push({ phase: "feedback", text: fb?.trim().slice(0, 40) });
      await cont.click();
    }
  }
  if (!completed) throw new Error("Review never reported completion");
  record("review-activities", "PASS", JSON.stringify(trace));

  // 5. Progress remains accessible
  await page.getByRole("link", { name: "Progress" }).first().click();
  await page.waitForURL("**/progress");
  await page.getByRole("heading", { name: "Progress", level: 1 }).waitFor();
  const rows = await page.locator(".skill-row").count();
  record("progress-accessible", "PASS", rows > 0 ? `${rows} assessed skill rows` : "accessible");

  await page.screenshot({ path: "review-leg-proof.png", fullPage: true });
} catch (error) {
  record("REVIEW-LEG", "FAIL", String(error).split("\n")[0]);
  try {
    await page.screenshot({ path: "review-leg-failure.png", fullPage: true });
    console.log("failure screenshot: deeplingo_web/review-leg-failure.png");
  } catch {
    /* ignore */
  }
} finally {
  await browser.close();
  const cleanupStatus = cleanupLearner();
  console.log("\n=== WEB-7R REVIEW RUNTIME PROOF ===");
  for (const r of results) {
    console.log(`${r.status.padEnd(7)} ${r.step}${r.detail ? " ” " + r.detail : ""}`);
  }
  const failed = results.find((r) => r.status === "FAIL" || r.status === "PARTIAL");
  if (failed) {
    console.log(`gate: NOT PROVEN (${failed.status} at ${failed.step})`);
    process.exit(1);
  }
  if (cleanupStatus === "failed") {
    console.log("gate: cleanup failed ” disposable learner may remain");
    process.exit(1);
  }
  console.log("gate: PROVEN");
  process.exit(0);
}
