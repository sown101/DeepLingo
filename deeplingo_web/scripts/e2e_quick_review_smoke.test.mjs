import assert from "node:assert/strict";
import test from "node:test";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { allowedQuickReviewRequest, installQuickReviewFence, receipt, main, verifyServerEvidence } from "./e2e_quick_review_smoke.mjs";

test("Quick review permits its exact stored MCQ path and rejects all paid actions", () => {
  assert.equal(allowedQuickReviewRequest("POST", "/learner/me/quick-review/sessions"), true);
  assert.equal(allowedQuickReviewRequest("POST", "/learner/me/session-activities/a/answer"), true);
  assert.equal(allowedQuickReviewRequest("POST", "/learner/me/session-activities/a/attempts"), false);
  assert.equal(allowedQuickReviewRequest("POST", "/learner/me/attempts/b/assess"), false);
  for (const p of ["/learner/me/library/videos", "/learner/me/library/videos/a/workspace/region",
    "/learner/me/companion/sessions", "/learner/me/library/videos/a/lookup", "/learner/me/words",
    "/learner/me/library/videos/a/shadowing/assessments"])
    assert.equal(allowedQuickReviewRequest("POST", p), false, p);
});

test("the notebook selector may read lists while list mutations stay blocked", () => {
  assert.equal(allowedQuickReviewRequest("GET", "/learner/me/lists"), true);
  assert.equal(allowedQuickReviewRequest("POST", "/learner/me/lists"), false);
  assert.equal(allowedQuickReviewRequest("DELETE", "/learner/me/lists/a"), false);
});

test("write-once receipts retain the original evidence", () => {
  const dir = mkdtempSync(join(tmpdir(), "qr-receipt-"));
  const p = join(dir, "run.json");
  receipt(p, { original: true });
  assert.throws(() => receipt(p, { original: false }));
  assert.equal(JSON.parse(readFileSync(p, "utf8")).original, true);
});

const config = { web_origin: "https://web.invalid", api_base: "https://api.invalid/api/v1/v3", supabase_url: "https://auth.invalid" };
async function fenceRequest(method, url, write = () => {}) {
  let handler, continued = false, aborted = false;
  const fence = await installQuickReviewFence({ route: async (_, f) => { handler = f; } }, config, write);
  await handler({ request: () => ({ method: () => method, url: () => url, resourceType: () => "fetch" }),
    continue: async () => { continued = true; }, abort: async () => { aborted = true; } });
  return { ...fence, continued, aborted };
}
test("failure to save before send prevents the mutating API call", async () => {
  const result = await fenceRequest("POST", config.api_base + "/learner/me/quick-review/sessions", () => { throw Error("disk"); });
  assert.equal(result.continued, false);
  assert.equal(result.aborted, true);
  assert.deepEqual(result.violations, ["evidence_write_failed_before_send"]);
});
test("fence refuses another API host and same-origin arbitrary services", async () => {
  for (const url of ["https://other.invalid/api/v1/v3/learner/me/quick-review", config.web_origin + "/backend/companion"]) {
    const result = await fenceRequest("GET", url);
    assert.equal(result.aborted, true);
    assert.equal(result.continued, false);
  }
});
test("fence journals a request before continuing", async () => {
  const records = [];
  const result = await fenceRequest("POST", config.api_base + "/learner/me/session-activities/a/answer", (n, v) => records.push([n, v]));
  assert.equal(result.continued, true);
  assert.equal(records[0][1].state, "unknown");
});

test("entry defaults to preparation, without any dev request", async () => {
  const dir = mkdtempSync(join(tmpdir(), "qr-config-"));
  const file = join(dir, "config.json");
  writeFileSync(file, JSON.stringify({ ...config, run_id: "1832a82a-8050-47af-81a1-5427ec4bfd87" }));
  await assert.rejects(main(["--config", file, "--out", join(dir, "run")]), /no dev calls/);
});

test("server proof needs one graded Attempt per answered question", () => {
  const browser = { session_id: "s", activity_count: 1, answered: 1,
    mcqs: [{ activity_id: "a", submission_id: "k", outcome: "correct" }] };
  const e = { rows: {
    learning_sessions: [{ id: "s" }], session_activities: [{ id: "a", session_id: "s" }],
    attempts: [{ id: "t", activity_id: "a", submission_id: "k", outcome: "correct", graded_at: "2026-10-27T00:00:00Z" }],
    review_states: [{ id: "r" }], learner_videos: [],
  } };
  assert.equal(verifyServerEvidence(e, browser), true);
  const other = structuredClone(e); other.rows.attempts[0].submission_id = "other";
  assert.throws(() => verifyServerEvidence(other, browser), /graded_attempt_missing/);
  const ungraded = structuredClone(e); ungraded.rows.attempts[0].graded_at = null;
  assert.throws(() => verifyServerEvidence(ungraded, browser), /graded_attempt_missing/);
  const wrongOutcome = structuredClone(e); wrongOutcome.rows.attempts[0].outcome = "incorrect";
  assert.throws(() => verifyServerEvidence(wrongOutcome, browser), /graded_attempt_missing/);
});


import { backendRuntimeIdentity, captureRuntime } from "./m1_smoke_evidence.mjs";
import { fingerprint, distFingerprint, BUILD_INPUTS } from "./release_lib.mjs";
import { mkdirSync } from "node:fs";

function runtimeFixture() {
  const root = mkdtempSync(join(tmpdir(), "qr-runtime-"));
  mkdirSync(join(root, "release")); mkdirSync(join(root, "dist"));
  writeFileSync(join(root, "dist", "index.html"), "<html>runtime</html>");
  const inspect = join(root, "deployed-inspect.json");
  writeFileSync(inspect, JSON.stringify([{ Id: "a".repeat(64), Image: "sha256:" + "b".repeat(64),
    Config: { Env: ["ENVIRONMENT=development", "SUPABASE_URL=" + config.supabase_url, "PRIVATE_KEY=never-export"],
      Labels: { "org.opencontainers.image.revision": "deployed-revision" } } }]));
  const c = { ...config, backend_runtime_inspect: inspect, backend_observed_at: new Date().toISOString() };
  writeFileSync(join(root, "release/build-record.json"), JSON.stringify({
    build_inputs: fingerprint(root, BUILD_INPUTS), dist: distFingerprint(root),
    config: { values: { VITE_API_BASE_URL: config.api_base, VITE_SUPABASE_URL: config.supabase_url } },
  }));
  return { root, config: c };
}
test("runtime receipt uses deployed image/revision and never copies container secrets", () => {
  const { config: c } = runtimeFixture();
  const identity = backendRuntimeIdentity(c);
  assert.equal(identity.revision, "deployed-revision");
  assert.equal(identity.image_digest, "sha256:" + "b".repeat(64));
  assert.doesNotMatch(JSON.stringify(identity), /never-export|PRIVATE_KEY/);
  assert.throws(() => backendRuntimeIdentity(config), /required/);
  assert.throws(() => backendRuntimeIdentity({ ...c, supabase_url: "https://wrong.invalid" }), /mismatch/);
  assert.throws(() => backendRuntimeIdentity({ ...c, backend_observed_at: "2020-01-01T00:00:00Z" }), /stale/);
});
test("runtime verification hashes the actual served web and backend, and rejects changed bytes", async () => {
  const f = runtimeFixture();
  const responses = (changed = false) => async (url) => {
    const path = new URL(url).pathname;
    return new Response(path === "/index.html" ? (changed ? "other revision" : "<html>runtime</html>") :
      path === "/health" ? JSON.stringify({ environment: "development", status: "healthy" }) : "{}");
  };
  const result = await captureRuntime(f.config, { root: f.root, fetcher: responses() });
  assert.equal(result.backend.revision, "deployed-revision");
  assert.equal(result.web.served_files.length, 1);
  await assert.rejects(captureRuntime(f.config, { root: f.root, fetcher: responses(true) }), /artifact_mismatch/);
});
test("an existing output directory cannot be reused, even when the caller requests another run", async () => {
  const dir = mkdtempSync(join(tmpdir(), "qr-reuse-"));
  const file = join(dir, "config.json");
  writeFileSync(file, JSON.stringify({ ...config, run_id: "b87ef50d-6ebd-45eb-9111-2e6a6a26c9f3" }));
  await assert.rejects(main(["--config", file, "--out", dir, "--allow-dev-write"]), /EEXIST/);
});
