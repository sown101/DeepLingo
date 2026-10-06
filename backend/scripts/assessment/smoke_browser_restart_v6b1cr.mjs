// Real React/hosted-Auth proof with one persistent Chromium profile and two
// distinct OS browser processes. Private fixture secrets are never logged.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { once } from 'node:events';

const root = 'D:/DeepLingo/deeplingo_web';
const require = createRequire(path.join(root, 'package.json'));
const { chromium } = require('playwright');
const directory = process.argv[2];
const runtime = JSON.parse(fs.readFileSync(path.join(directory, 'runtime.json'), 'utf8'));
const userA = runtime.users.find(user => user.label === 'browser_a');
const userB = runtime.users.find(user => user.label === 'browser_b');
const config = runtime.public_config;
assert.equal(config.SUPABASE_URL, 'https://sqlcckgdfxyrepqawahn.supabase.co');
const origin = 'http://127.0.0.1:18104';
const profile = path.join(directory, 'browser-profile');
const control = async command => {
  const response = await fetch('http://127.0.0.1:18103/__proof', { method: 'POST', body: JSON.stringify(command) });
  assert.equal(response.status, 200);
  return response.json();
};
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const env = { ...process.env,
  VITE_API_BASE_URL: config.DEEPLINGO_API_BASE_URL,
  VITE_SUPABASE_URL: config.SUPABASE_URL,
  VITE_SUPABASE_PUBLISHABLE_KEY: config.SUPABASE_PUBLISHABLE_KEY,
};
let vite, child, browser;
async function launch() {
  try {
    await fetch('http://127.0.0.1:18105/json/version');
    throw Error('Debug port occupied; refusing to attach to another browser');
  } catch (error) { if (!(error instanceof TypeError)) throw error; }
  child = spawn(chromium.executablePath(), [
    '--headless', '--enable-automation', '--no-first-run',
    '--remote-debugging-port=18105', `--user-data-dir=${profile}`, 'about:blank',
  ], { windowsHide: true, stdio: 'ignore' });
  for (let i = 0; i < 80; i++) {
    try {
      if (child.exitCode !== null) throw Error(`Owned browser exited: ${child.exitCode}`);
      browser = await chromium.connectOverCDP('http://127.0.0.1:18105');
      const session = await browser.newBrowserCDPSession();
      const command = await session.send('Browser.getBrowserCommandLine');
      assert(command.arguments.includes(`--user-data-dir=${profile}`), 'Wrong browser profile');
      return browser.contexts()[0];
    } catch (error) {
      if (child.exitCode !== null) throw error;
      await sleep(250);
    }
  }
  throw Error('Owned browser readiness timeout');
}
async function stopBrowser() {
  if (!child || child.exitCode !== null) return;
  const exited = once(child, 'exit');
  child.kill(); // Only this task's direct browser process.
  await exited;
  browser = undefined;
}
async function readPending(page) {
  return page.evaluate(async () => {
    const db = await new Promise((resolve, reject) => {
      const request = indexedDB.open('deeplingo.pending-submissions', 1);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    const value = await new Promise((resolve, reject) => {
      const request = db.transaction('transport', 'readonly').objectStore('transport').get('v2');
      request.onsuccess = () => resolve(request.result ?? null);
      request.onerror = () => reject(request.error);
    });
    db.close();
    return value;
  });
}
async function diagnostic(page) {
  await page.route('**/__diagnostic', route => route.fulfill({ contentType: 'text/html', body: '<!doctype html><title>Storage inspection only</title>' }));
  await page.goto(`${origin}/__diagnostic`);
  const authPrincipal = await page.evaluate(() => {
    const raw = localStorage.getItem('sb-sqlcckgdfxyrepqawahn-auth-token');
    return raw ? JSON.parse(raw)?.user?.id ?? null : null;
  });
  return { pending: await readPending(page), authPrincipal };
}
async function signin(page, user) {
  await page.goto(`${origin}/signin`);
  await Promise.race([
    page.getByLabel('Email', { exact: true }).waitFor({ timeout: 90000 }),
    page.getByRole('button', { name: 'Sign out', exact: true }).waitFor({ timeout: 90000 }),
  ]);
  if (await page.getByRole('button', { name: 'Sign out', exact: true }).isVisible()) return;
  await page.getByLabel('Email', { exact: true }).fill(user.email);
  await page.getByLabel('Password', { exact: true }).fill(user.password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await page.waitForURL('**/home', { timeout: 90000 });
}
async function waitForCommit(before) {
  for (let i = 0; i < 100; i++) {
    const records = (await control({})).requests;
    if (records.length > before) return records.at(-1);
    await sleep(250);
  }
  throw Error('Committed Attempt not recorded');
}
async function authenticatedPost(page, relativePath, body) {
  return page.evaluate(async ({ relativePath, body }) => {
    const stored = JSON.parse(localStorage.getItem('sb-sqlcckgdfxyrepqawahn-auth-token') || 'null');
    const response = await fetch(`http://127.0.0.1:18103/api/v1/v3${relativePath}`, {
      method: 'POST', headers: { Authorization: `Bearer ${stored.access_token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    return { status: response.status };
  }, { relativePath, body });
}

try {
  try { await fetch(origin); throw Error('Vite port occupied; refusing to use an existing server'); }
  catch (error) { if (!(error instanceof TypeError)) throw error; }
  vite = spawn(process.execPath, [path.join(root, 'node_modules/vite/bin/vite.js'), '--host', '127.0.0.1', '--port', '18104', '--strictPort'],
    { cwd: root, env, windowsHide: true, stdio: 'ignore' });
  for (let i = 0; i < 80; i++) {
    try { if ((await fetch(origin)).ok) break; } catch {}
    await sleep(250);
  }
  let context = await launch();
  let page = await context.newPage();
  await signin(page, userA);
  const practice = `${origin}/library/videos/${userA.library_item_id}/practice`;
  await page.goto(practice);
  await page.getByRole('textbox').last().waitFor({ timeout: 90000 });
  await page.getByRole('textbox').last().fill('v6b1cr browser transport input');
  const before = (await control({ arm_loss: 1 })).requests.length;
  await page.getByRole('button', { name: 'Check', exact: true }).click();
  const first = await waitForCommit(before);
  assert(first.receipt_deliberately_lost_after_commit);
  const auditBefore = (await control({ audit_key: first.submission_id, user_id: userA.user_id })).audit;
  assert.equal(auditBefore.attempt_count_for_key, 1);
  assert.equal(auditBefore.attempt_id, first.attempt_id);
  const saved = await readPending(page);
  assert.equal(saved.principalId, userA.user_id);
  assert.equal(Object.values(saved.records)[0].submissionId, first.submission_id);
  const oldPid = child.pid;
  await stopBrowser();
  context = await launch();
  assert.notEqual(child.pid, oldPid);
  page = await context.newPage();
  const disk = await diagnostic(page);
  assert.equal(disk.authPrincipal, userA.user_id, 'Hosted Auth did not restore from profile');
  assert.equal(disk.pending?.principalId, userA.user_id, 'Pending lost across browser process death');
  assert.equal(Object.values(disk.pending.records)[0].submissionId, first.submission_id);
  await page.goto(practice);
  await page.getByRole('button', { name: 'Continue', exact: true }).waitFor({ timeout: 90000 });
  const repeated = (await control({})).requests.filter(record => record.submission_id === first.submission_id);
  assert.equal(repeated.length, 2);
  assert.equal(repeated[1].attempt_id, first.attempt_id);
  assert.equal(repeated[1].created, false);
  assert.equal(repeated[1].raw_sha256, first.raw_sha256);
  assert.equal(await readPending(page), null);
  const graded = (await control({ audit_key: first.submission_id, user_id: userA.user_id })).audit;
  assert.equal(graded.attempt_count_for_key, 1);
  assert.equal(graded.assessments, 1);
  assert.equal(graded.applications, 1);
  assert.equal(graded.review_events, 1);
  const attemptPath = `/learner/me/session-activities/${first.activity_id}/attempts`;
  assert.equal((await authenticatedPost(page, attemptPath, { submission_id: first.submission_id, raw_response: { text: 'changed payload' } })).status, 409);
  assert.equal((await authenticatedPost(page, `/learner/me/attempts/${first.attempt_id}/assess`, {})).status, 200);
  const afterReplay = (await control({ audit_key: first.submission_id, user_id: userA.user_id })).audit;
  assert.equal(afterReplay.snapshot_sha256, graded.snapshot_sha256);
  await control({ evidence: { browser_process_restart: {
    passed: true, old_pid: oldPid, new_pid: child.pid, same_profile: true,
    auth_restored_principal: disk.authPrincipal, pending_restored_original_key: true,
    submission_id: first.submission_id, attempt_before_restart: first.attempt_id,
    attempt_after_reconciliation: repeated[1].attempt_id, durable_attempt_count: graded.attempt_count_for_key,
    raw_sha256: first.raw_sha256, committed_receipt_lost: true,
    assessment_count: graded.assessments, application_count: graded.applications,
    review_event_count: graded.review_events, review_states: graded.review_states,
    graded_snapshot_unchanged_after_replays: graded.snapshot_sha256 === afterReplay.snapshot_sha256,
    pending_cleared_after_feedback: true,
  } } });

  // A second unknown-receipt command tests account isolation after another
  // full browser-process restart, not merely after a page reload.
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  await page.getByRole('textbox').last().waitFor({ timeout: 90000 });
  await page.getByRole('textbox').last().fill('v6b1cr isolated browser input');
  const isolationBefore = (await control({ arm_loss: 1 })).requests.length;
  await page.getByRole('button', { name: 'Check', exact: true }).click();
  const isolated = await waitForCommit(isolationBefore);
  assert.equal((await readPending(page)).principalId, userA.user_id);
  const isolationOldPid = child.pid;
  await stopBrowser();
  context = await launch();
  assert.notEqual(child.pid, isolationOldPid);
  page = await context.newPage();
  const isolationDisk = await diagnostic(page);
  assert.equal(isolationDisk.pending?.principalId, userA.user_id);
  await page.goto(`${origin}/signin`);
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await page.waitForURL('**/signin', { timeout: 30000 });
  await signin(page, userB);
  await page.goto(`${origin}/library/videos/${userB.library_item_id}/practice`);
  await page.getByRole('textbox').last().waitFor({ timeout: 90000 });
  assert.equal(await readPending(page), null);
  const isolationAfter = (await control({})).requests.filter(record => record.submission_id === isolated.submission_id);
  assert.equal(isolationAfter.length, 1);
  await control({ evidence: { principal_isolation_after_restart: {
    passed: true, old_pid: isolationOldPid, new_pid: child.pid,
    pending_a_submission_id: isolated.submission_id,
    b_user_id: userB.user_id, a_request_count_after_b_login: isolationAfter.length,
    a_pending_absent_for_b: true,
  } } });
  console.log(JSON.stringify({ status: 'PASS', browser_process_restart: true, principal_isolation: true }));
} catch (error) {
  const message = String(error?.message ?? error);
  const safe = message.replaceAll(userA.email, '[redacted]').replaceAll(userB.email, '[redacted]')
    .replaceAll(userA.password, '[redacted]').replaceAll(userB.password, '[redacted]');
  console.log(JSON.stringify({ status: 'FAILED', type: error?.name ?? 'Error', safe_detail: safe }));
  process.exitCode = 1;
} finally {
  if (child?.exitCode === null) await stopBrowser();
  if (vite?.exitCode === null) vite.kill();
  try { await control({ finish: true }); } catch {}
}
