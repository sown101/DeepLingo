// Real React + hosted development Auth/API. No routed/mock backend responses.
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import assert from 'node:assert/strict';
const root = 'D:/DeepLingo/deeplingo_web';
const require = createRequire(path.join(root, 'package.json'));
const { chromium } = require('playwright');
const directory = process.argv[2];
const runtime = JSON.parse(fs.readFileSync(path.join(directory, 'runtime.json'), 'utf8'));
const userA = runtime.users.find(u => u.label === 'account_b');
const userB = runtime.users.find(u => u.label === 'android');
const control = async command => (await fetch('http://127.0.0.1:18103/__proof', { method: 'POST', body: JSON.stringify(command) })).json();
const config = runtime.public_config;
assert.equal(config.SUPABASE_URL, 'https://sqlcckgdfxyrepqawahn.supabase.co');
const env = {...process.env, VITE_API_BASE_URL: config.DEEPLINGO_API_BASE_URL, VITE_SUPABASE_URL: config.SUPABASE_URL, VITE_SUPABASE_PUBLISHABLE_KEY: config.SUPABASE_PUBLISHABLE_KEY};
const vite = spawn(process.execPath, [path.join(root, 'node_modules/vite/bin/vite.js'), '--host', '127.0.0.1', '--port', '18104', '--strictPort'], {cwd: root, env, windowsHide: true, stdio: 'ignore'});
let child, browser;
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function launch() {
  try {
    await fetch('http://127.0.0.1:18105/json/version');
    throw Error('Debug port already in use; do not attach to another browser');
  } catch (error) { if (!(error instanceof TypeError)) throw error; }
  child = spawn(chromium.executablePath(), ['--headless', '--enable-automation', '--no-first-run', '--remote-debugging-port=18105', `--user-data-dir=${path.join(directory, 'browser-profile')}`, 'about:blank'], {windowsHide: true, stdio: 'ignore'});
  for (let i = 0; i < 60; i++) {
    try {
      browser = await chromium.connectOverCDP('http://127.0.0.1:18105');
      const session = await browser.newBrowserCDPSession();
      const command = await session.send('Browser.getBrowserCommandLine');
      assert(command.arguments.includes(`--user-data-dir=${path.join(directory, 'browser-profile')}`), 'Foreign browser profile');
      return browser.contexts()[0];
    }
    catch { await sleep(250); }
  }
  throw Error('Owned browser readiness timeout');
}
async function killBrowser() {
  const stopped = once(child, 'exit');
  child.kill();
  await stopped;
}
async function signin(page, user) {
  await page.goto('http://127.0.0.1:18104/signin');
  await Promise.race([page.getByLabel('Email', {exact: true}).waitFor({timeout: 90000}), page.getByRole('button', {name: 'Sign out', exact: true}).waitFor({timeout: 90000})]);
  if (await page.getByRole('button', {name: 'Sign out', exact: true}).isVisible()) return;
  await page.getByLabel('Email', {exact: true}).fill(user.email);
  await page.getByLabel('Password', {exact: true}).fill(user.password);
  await page.getByRole('button', {name: 'Sign in', exact: true}).click();
  await page.waitForURL('**/home', {timeout: 90000});
}
const pending = page => page.evaluate(() => JSON.parse(localStorage.getItem('deeplingo.pending-submissions.v1') || 'null'));
async function waitForCommit(before) {
  for (let i=0; i<100; i++) {
    const data = await control({});
    if (data.requests.length > before) return data.requests.at(-1);
    await sleep(300);
  }
  throw Error('Committed receipt not recorded');
}
try {
  for (let i=0; i<60; i++) {
    try { if ((await fetch('http://127.0.0.1:18104')).ok) break; } catch {}
    await sleep(300);
  }
  let context = await launch();
  let page = await context.newPage();
  if (process.argv.includes('--diagnose')) {
    await page.route('**/__diagnostic', r => r.fulfill({contentType: 'text/html', body: '<html><body>diagnostic</body></html>'}));
    await page.goto('http://127.0.0.1:18104/__diagnostic');
    const disk = await page.evaluate(() => {
      const p = JSON.parse(localStorage.getItem('deeplingo.pending-submissions.v1') || 'null');
      const a = JSON.parse(localStorage.getItem('sb-sqlcckgdfxyrepqawahn-auth-token') || 'null');
      return {hasAuth: !!a, principalId: a?.user?.id, pendingPrincipal: p?.principalId, pendingKeys: Object.keys(p?.records || {})};
    });
    await page.goto(`http://127.0.0.1:18104/library/videos/${userA.library_item_id}/practice`);
    await sleep(12000);
    console.log(JSON.stringify({diagnostic: disk, path: new URL(page.url()).pathname, headings: await page.locator('h1,h2,button,[role=alert]').allTextContents()}));
    await killBrowser();
    vite.kill();
    process.exit(0);
  }
  await signin(page, userA);
  const practice = `http://127.0.0.1:18104/library/videos/${userA.library_item_id}/practice`;
  await page.goto(practice);
  const input = page.getByRole('textbox').last();
  await input.waitFor({timeout: 90000});
  await input.fill('v6b1c browser learner input');
  const before = (await control({arm_loss: 1})).requests.length;
  await page.getByRole('button', {name: 'Check', exact: true}).click();
  const first = await waitForCommit(before);
  assert.equal(first.receipt_deliberately_lost_after_commit, true);
  const saved = await pending(page);
  assert.equal(saved.principalId, userA.user_id);
  const item = Object.values(saved.records)[0];
  assert.equal(item.submissionId, first.submission_id);
  assert.equal(item.attemptId, undefined);
  const oldPid = child.pid;
  const processStop = process.argv.includes('--process-stop');
  if (processStop) {
    await killBrowser();
    context = await launch();
    page = await context.newPage();
    await page.route('**/__diagnostic', r => r.fulfill({contentType: 'text/html', body: '<html><body></body></html>'}));
    await page.goto('http://127.0.0.1:18104/__diagnostic');
    const savedAfterDeath = await pending(page);
    if (savedAfterDeath?.principalId !== userA.user_id) {
      await control({evidence: {react_whole_browser_restart_gate: {tested: true, passed: false, old_pid: oldPid, new_pid: child.pid, pending_missing_after_process_stop: true, submission_id: first.submission_id, not_used_for_debt_closure: true}}});
      throw Error('Pending submission missing after whole-browser process stop');
    }
    await page.goto(practice);
  } else {
    await page.reload(); // Real browser reload, not an OS process-death proof.
  }
  await page.getByRole('button', {name: 'Continue', exact: true}).waitFor({timeout: 90000});
  const repeated = (await control({})).requests.filter(r => r.submission_id === first.submission_id);
  assert.equal(repeated.length, 2);
  assert.equal(repeated[1].attempt_id, first.attempt_id);
  assert.equal(repeated[1].created, false);
  assert.equal(repeated[1].raw_sha256, first.raw_sha256);
  assert.equal(await pending(page), null);
  await control({evidence: {[processStop ? 'react_whole_browser_restart_gate' : 'react_live_browser_reload']: {passed: true, tested: true, browser_pid: oldPid, process_death: processStop, submission_id: first.submission_id, attempt_id: first.attempt_id, lost_receipt_after_commit: true, real_hosted_auth: true, original_key_reused: true, feedback_rendered: true, pending_cleared_after_feedback: true}}});
  await page.getByRole('button', {name: 'Continue', exact: true}).click();
  await page.getByRole('textbox').last().waitFor({timeout: 90000});
  await page.getByRole('textbox').last().fill('v6b1c isolated browser pending');
  const isolationBefore = (await control({arm_loss: 1})).requests.length;
  await page.getByRole('button', {name: 'Check', exact: true}).click();
  const isolated = await waitForCommit(isolationBefore);
  assert.equal((await pending(page)).principalId, userA.user_id);
  await page.getByRole('button', {name: 'Sign out', exact: true}).click();
  await page.waitForURL('**/signin', {timeout: 30000});
  assert.equal(await pending(page), null);
  await signin(page, userB);
  await page.goto(`http://127.0.0.1:18104/library/videos/${userB.library_item_id}/practice`);
  await page.getByRole('textbox').last().waitFor({timeout: 90000});
  assert.equal(await pending(page), null);
  const isolationAfter = (await control({})).requests.filter(r => r.submission_id === isolated.submission_id);
  assert.equal(isolationAfter.length, 1);
  await control({evidence: {react_principal_isolation: {pending_user_a: userA.user_id, user_b: userB.user_id, submission_id: isolated.submission_id, logout_cleared: true, b_did_not_restore_or_reconcile: true}}});
  console.log(JSON.stringify({react_live_reload: 'PASS', react_live_principal_isolation: 'PASS'}));
} catch (error) {
  console.log(JSON.stringify({react_live_status: 'FAILED', error_type: error.name, stage_detail: error.message.replaceAll(userA.email, '[redacted]').replaceAll(userB.email, '[redacted]').replaceAll(userA.password, '[redacted]').replaceAll(userB.password, '[redacted]')}));
  process.exitCode = 1;
} finally {
  if (child && child.exitCode === null) await killBrowser();
  vite.kill();
}
