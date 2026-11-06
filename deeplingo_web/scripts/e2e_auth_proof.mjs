// WEB-8D — Real Supabase Auth runtime proof (NO mocks, NO localStorage injection).
//
// Fresh browser context → real sign in against the real development Supabase
// project → onboarding gate (incomplete learner) → onboarding completion →
// Home → hard refresh (persisted session restores) → protected route stays
// authenticated → logout → protected route redirects to sign-in.
//
// Also captures browser console errors and learner API request headers/bodies
// for the security/network audit.
//
// Usage: node scripts/e2e_auth_proof.mjs <state-json-path>
import { chromium } from "playwright";
import { readFileSync } from "node:fs";
import { setTimeout as sleep } from "node:timers/promises";

const statePath = process.argv[2];
const learner = JSON.parse(readFileSync(statePath, "utf-8"));
const BASE = "http://localhost:5173";

const results = [];
function record(step, status, detail = "") {
  results.push({ step, status, detail });
  console.log(`[${status}] ${step}${detail ? " — " + detail : ""}`);
}

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
const page = await context.newPage();
page.setDefaultTimeout(20_000);

const consoleErrors = [];
page.on("console", (msg) => {
  if (msg.type() === "error") consoleErrors.push(msg.text().slice(0, 200));
});
page.on("pageerror", (err) => consoleErrors.push(`PAGEERROR: ${String(err).slice(0, 200)}`));

const apiCalls = [];
page.on("request", (req) => {
  const url = new URL(req.url());
  if (url.pathname.startsWith("/api/v1/v3/")) {
    apiCalls.push({
      method: req.method(),
      path: url.pathname,
      auth: req.headers()["authorization"]?.slice(0, 12) ?? null,
      body: req.postData()?.slice(0, 300) ?? null,
    });
  }
});

try {
  // 1. Fresh context: unauthenticated /home redirects to sign-in
  await page.goto(`${BASE}/home`);
  await page.waitForURL("**/signin");
  record("fresh-context-guard", "PASS", "unauthenticated /home redirected to /signin");

  // 2. Real sign in against real Supabase Auth
  await page.fill("#email", learner.email);
  await page.fill("#password", learner.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();

  // 3. Incomplete learner → onboarding gate
  await page.waitForURL("**/onboarding", { timeout: 30_000 });
  await page.locator("#learning").waitFor();
  record("real-sign-in", "PASS", "real Supabase Auth sign-in; incomplete learner routed to onboarding");

  // 4. Complete onboarding via real APIs
  await page.selectOption("#learning", "en");
  await page.selectOption("#support", "vi");
  await page.getByRole("button", { name: "Start learning" }).click();
  await page.waitForURL("**/home", { timeout: 30_000 });
  await page.getByRole("heading", { name: "Home", level: 1 }).waitFor();
  record("onboarding-gate-incomplete", "PASS", "complete learner profile via real APIs; gated to Home");

  // 5. Complete learner revisiting /onboarding is redirected to /home
  await page.goto(`${BASE}/onboarding`);
  await page.waitForURL("**/home", { timeout: 15_000 });
  record("onboarding-gate-complete", "PASS", "complete learner redirected away from onboarding");

  // 6. HARD browser refresh — persisted session must restore
  await page.reload();
  await page.getByRole("heading", { name: "Home", level: 1 }).waitFor({ timeout: 20_000 });
  const stillOnHome = page.url().includes("/home");
  record("session-restore-refresh", stillOnHome ? "PASS" : "FAIL", "hard refresh keeps authenticated protected route");

  // 7. Navigate through protected lazy routes in the same session
  for (const [path, marker] of [
    ["/words/lists", "Notebooks"],
    ["/account", "Profile"],
  ]) {
    await page.goto(`${BASE}${path}`);
    await page.getByRole("heading", { name: marker, level: 1 }).waitFor();
  }
  record("lazy-routes-authenticated", "PASS", "Notebooks + Profile load under restored session");

  // 8. Logout from the shell
  await page.getByRole("button", { name: "Account menu", exact: true }).click();
  await page.getByRole("menuitem", { name: "Sign out", exact: true }).click();
  await page.waitForURL("**/signin", { timeout: 15_000 });
  record("logout", "PASS", "sign-out returns to sign-in");

  // 9. Protected route after logout redirects (session cleared)
  await page.goto(`${BASE}/home`);
  await page.waitForURL("**/signin", { timeout: 15_000 });
  record("post-logout-guard", "PASS", "protected route redirects to sign-in after logout");

  // 10. JWT + body audit of learner API calls
  const jwtCalls = apiCalls.filter((c) => c.auth !== null);
  const unauthorized = apiCalls.filter((c) => c.auth === null);
  const userIdBodies = apiCalls.filter((c) => c.body && /user_id/i.test(c.body));
  record(
    "network-audit",
    jwtCalls.length > 0 && userIdBodies.length === 0 ? "PASS" : "FAIL",
    `${jwtCalls.length} learner calls carried Bearer JWT; ${unauthorized.length} unauthenticated learner calls (expected only pre-auth redirects); ${userIdBodies.length} bodies contained user_id`,
  );
  console.log("sample authenticated calls:", JSON.stringify(jwtCalls.slice(0, 4)));
} catch (error) {
  record("AUTH-PROOF", "FAIL", String(error).split("\n")[0]);
  try {
    await page.screenshot({ path: "auth-proof-failure.png", fullPage: true });
  } catch {
    /* ignore */
  }
} finally {
  await browser.close();
  console.log("\nconsole errors during flow:", consoleErrors.length ? JSON.stringify(consoleErrors.slice(0, 6)) : "none");
  console.log("\n=== WEB-8D REAL AUTH RUNTIME PROOF ===");
  for (const r of results) {
    console.log(`${r.status.padEnd(7)} ${r.step}${r.detail ? " — " + r.detail : ""}`);
  }
  process.exit(results.some((r) => r.status === "FAIL") ? 1 : 0);
}
