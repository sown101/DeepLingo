// Quick review environment smoke only. Reuses the production UI helper; never enters workspace.
import { chromium } from "playwright";
import { createHash, randomUUID } from "node:crypto";
import { mkdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
import { quickReview, signIn } from "./m1_runtime_helpers.mjs";
import { receipt, captureRuntime } from "./m1_smoke_evidence.mjs";
export { receipt, captureRuntime } from "./m1_smoke_evidence.mjs";

const WEB = fileURLToPath(new URL("..", import.meta.url));
const BACKEND = resolve(WEB, "../backend");
const sha = (b) => createHash("sha256").update(b).digest("hex");
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export function allowedQuickReviewRequest(method, pathname) {
  if (method === "GET" && [
    "/learner/me/language-profile", "/languages", "/learner/me/library/videos",
    "/learner/me/continue-learning", "/learner/me/activity-calendar", "/learner/me/quick-review",
  ].includes(pathname)) return true;
  if (method === "GET" && /^\/learner\/me\/quick-review\/sessions\/[^/]+\/next$/.test(pathname)) return true;
  if (method === "POST" && pathname === "/learner/me/quick-review/sessions") return true;
  return method === "POST" && (
    /^\/learner\/me\/session-activities\/[^/]+\/attempts$/.test(pathname) ||
    /^\/learner\/me\/attempts\/[^/]+\/assess$/.test(pathname));
}

// Deny unknown API and external paths, including redirects to a second API host. Persist mutation
// reservations BEFORE route.continue; a failed evidence write must prevent the send.
export async function installQuickReviewFence(context, config, write = () => {}) {
  const api = new URL(config.api_base);
  const web = new URL(config.web_origin);
  const auth = new URL(config.supabase_url);
  const seen = [], violations = [];
  const pending = new WeakMap();
  context.on?.("response", (response) => {
    const n = pending.get(response.request());
    if (!n) return;
    try { write("receive-" + String(n).padStart(3, "0"), { status: response.status(), state: "http_response" }); }
    catch { violations.push("evidence_write_failed_after_send"); }
  });
  let index = 0;
  await context.route("**/*", async (route) => {
    const req = route.request(), url = new URL(req.url()), method = req.method();
    const prefix = api.pathname.replace(/\/$/, "");
    const isApi = url.origin === api.origin && url.pathname.startsWith(prefix + "/");
    const path = isApi ? url.pathname.slice(prefix.length) : url.pathname;
    const isAuth = url.origin === auth.origin && (
      (method === "POST" && url.pathname === "/auth/v1/token" && ["password", "refresh_token"].includes(url.searchParams.get("grant_type"))) ||
      (method === "GET" && url.pathname === "/auth/v1/user"));
    // API prefix takes precedence if the web and API share an origin. Only static documents/assets
    // on web origin are permitted; arbitrary same-origin service paths do not become an escape.
    const isWeb = url.origin === web.origin && method === "GET" &&
      (/^\/(signin|home|review\/quick)?$/.test(url.pathname) || /^\/(assets|src|node_modules|@vite|@react-refresh)\//.test(url.pathname) ||
       ["/@vite/client", "/@react-refresh", "/vite.svg"].includes(url.pathname));
    if ((isApi && allowedQuickReviewRequest(method, path)) || (!isApi && (isAuth || isWeb))) {
      seen.push({ method, path: isAuth ? "/auth/v1/token" : path });
      if (isApi && method !== "GET") {
        try { pending.set(req, ++index); write("send-" + String(index).padStart(3, "0"), { method, path, state: "unknown" }); }
        catch { violations.push("evidence_write_failed_before_send"); return route.abort(); }
      }
      return route.continue();
    }
    // Harmless cross-origin images are blocked as well. They do not count as an API attempt.
    if (req.resourceType() === "image") return route.abort();
    violations.push(method + " " + url.origin + path);
    return route.abort();
  });
  return { seen, violations };
}

export async function driveQuickReviewSmoke(page, { checkpoint = () => {} } = {}) {
  const observations = await quickReview(page, { strict: true, onStep: checkpoint });
  if (observations.answered < 1 || observations.server_completed !== true)
    throw new Error("MCQ assessment/completion not proven");
  return observations;
}


function backend(action, configPath, runDir) {
  const py = process.env.DEEPLINGO_E2E_PYTHON ?? join(BACKEND, "venv/Scripts/python.exe");
  const args = ["-m", "scripts.learning.quick_review_smoke", action, "--config", configPath, "--run-dir", runDir];
  if (["setup", "cleanup"].includes(action)) args.push("--allow-dev-write");
  const r = spawnSync(py, args, { cwd: BACKEND, encoding: "utf8", windowsHide: true });
  // Never echo raw stdout/stderr, Auth errors or credential state. Preserve only safe status/type.
  if (r.status !== 0) {
    let reason = null;
    try { reason = JSON.parse(r.stdout.trim()).reason; } catch { /* unknown stays unknown */ }
    receipt(join(runDir, action + "-error-" + randomUUID() + ".json"),
      { action, status: "failed", reason: typeof reason === "string" ? reason : "unavailable" });
    throw new Error("backend_" + action + "_failed");
  }
  return JSON.parse(r.stdout.trim());
}

export function verifyServerEvidence(evidence, browser) {
  const rows = evidence.rows;
  const sessions = rows.learning_sessions.filter((r) => r.id === browser.session_id);
  const activities = rows.session_activities.filter((r) => r.session_id === browser.session_id);
  if (!evidence.mastery_unchanged || !evidence.skills_unchanged || sessions.length !== 1 ||
      activities.length !== browser.activity_count || rows.attempts.length !== browser.answered ||
      rows.assessments.length !== browser.answered || rows.assessment_applications.length !== browser.answered ||
      rows.review_states.length < 1 || rows.learner_videos.length !== 0)
    throw new Error("server_effects_not_proven");
  for (const mcq of browser.mcqs) {
    const attempt = rows.attempts.find((r) => r.id === mcq.attempt_id && r.activity_id === mcq.activity_id);
    const assessment = rows.assessments.find((r) => r.attempt_id === mcq.attempt_id);
    if (!attempt || !assessment || !rows.assessment_applications.some((r) => r.assessment_id === assessment.id))
      throw new Error("attempt_assessment_application_chain_missing");
  }
  return true;
}

export async function main(argv = process.argv.slice(2)) {
  const get = (flag) => { const i = argv.indexOf(flag); return i < 0 ? null : argv[i + 1]; };
  const configPath = get("--config"), out = get("--out");
  if (!configPath || !out) throw new Error("usage: --config <json> --out <new run directory> [--allow-dev-write | --cleanup]");
  const config = JSON.parse(readFileSync(configPath, "utf8"));
  if (!uuid.test(config.run_id)) throw new Error("run_id_must_be_uuid");
  for (const k of ["web_origin", "api_base", "supabase_url"]) {
    const url = new URL(config[k]);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || url.search || url.hash)
      throw new Error("invalid_target:" + k);
  }
  const runDir = resolve(out);
  if (!argv.includes("--allow-dev-write")) throw new Error("preparation only: no dev calls without --allow-dev-write");
  if (argv.includes("--cleanup")) {
    const claim = JSON.parse(readFileSync(join(runDir, "run.json"), "utf8"));
    if (claim.run_id !== config.run_id || claim.config_sha256 !== sha(readFileSync(configPath)))
      throw new Error("recovery_run_or_config_mismatch");
    const cleanup = backend("cleanup", resolve(configPath), runDir);
    return cleanup.status === "passed" ? 0 : 1;
  }
  mkdirSync(runDir); // refusing an existing directory prevents run id/output reuse
  const lock = resolve(dirname(runDir), ".m1-quick-review-" + config.run_id + ".json");
  receipt(lock, { run_id: config.run_id, directory: runDir });
  receipt(join(runDir, "run.json"), { run_id: config.run_id, config_sha256: sha(readFileSync(configPath)),
    config, started_at: new Date().toISOString(), scope: "quick_review_environment_smoke_only" });
  const write = (name, value) => receipt(join(runDir, name + ".json"), value);
  const report = { run_id: config.run_id, functional: "not_proven", cleanup: "not_started",
    ai_calls_expected: 0, scope: "quick_review_environment_smoke_only", full_m1_acceptance: "not_proven" };
  let browser, setupStarted = false;
  try {
    write("runtime", await captureRuntime(config));
    backend("preflight", resolve(configPath), runDir);
    setupStarted = true;
    const learnerInfo = backend("setup", resolve(configPath), runDir);
    const learner = JSON.parse(readFileSync(learnerInfo.state_path, "utf8"));
    browser = await chromium.launch({ headless: true });
    const context = await browser.newContext({ serviceWorkers: "block" });
    const fence = await installQuickReviewFence(context, config, write);
    const page = await context.newPage();
    page.setDefaultTimeout(30000);
    await signIn(page, config.web_origin, learner);
    report.observations = await driveQuickReviewSmoke(page, {
      checkpoint: (stage, data) => write(stage, data),
    });
    const evidence = backend("collect", resolve(configPath), runDir);
    verifyServerEvidence(evidence, report.observations);
    write("requests", fence);
    if (fence.violations.length) throw new Error("unexpected_network_path");
    report.functional = "passed";
  } catch (error) {
    report.functional = "failed";
    report.error = error.message.startsWith("backend_") ? error.message : error.constructor.name;
  } finally {
    try { await browser?.close(); } catch { report.functional = "failed"; report.browser_close = "failed"; }
    // Save functional evidence before cleanup, including on failure. No cleanup after evidence failure.
    write("functional-before-cleanup", report);
    if (setupStarted) {
      try { report.cleanup = backend("cleanup", resolve(configPath), runDir).status; }
      catch { report.cleanup = "failed"; }
    } else report.cleanup = "not_needed";
    write("report", { ...report, finished_at: new Date().toISOString() });
  }
  console.log(JSON.stringify({ report: join(runDir, "report.json"), functional: report.functional, cleanup: report.cleanup }));
  return report.functional === "passed" && report.cleanup === "passed" ? 0 : 1;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().then((code) => { process.exitCode = code; }).catch((error) => {
    console.error(error.constructor.name + ": smoke refused; inspect durable receipts; no automatic retry");
    process.exitCode = 1;
  });
}
