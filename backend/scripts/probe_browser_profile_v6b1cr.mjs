// Isolates the previous CDP browser lifecycle from React/Auth/API.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { once } from 'node:events';

const require = createRequire('D:/DeepLingo/deeplingo_web/package.json');
const { chromium } = require('playwright');
const profile = process.argv[2];
if (!profile || !path.isAbsolute(profile)) throw Error('Explicit absolute private profile path required');
fs.mkdirSync(profile, { recursive: true });
const server = http.createServer((_request, response) => {
  response.writeHead(200, { 'Content-Type': 'text/html' });
  response.end('<!doctype html><title>Profile persistence probe</title>');
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const origin = `http://127.0.0.1:${server.address().port}`;
const key = 'deeplingo.v6b1cr.profile-sentinel';
const sentinel = crypto.randomUUID();
const graceful = process.argv.includes('--graceful');
const indexedDb = process.argv.includes('--indexeddb');
const delay = Number(process.argv.find(value => value.startsWith('--delay-ms='))?.split('=')[1] ?? '0');
let child;
let browser;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function launch() {
  try {
    await fetch('http://127.0.0.1:18115/json/version');
    throw Error('Debug port already occupied; refusing another browser');
  } catch (error) { if (!(error instanceof TypeError)) throw error; }
  child = spawn(chromium.executablePath(), [
    '--headless', '--enable-automation', '--no-first-run',
    '--remote-debugging-port=18115', `--user-data-dir=${profile}`, 'about:blank',
  ], { windowsHide: true, stdio: 'ignore' });
  for (let i = 0; i < 80; i++) {
    try {
      if (child.exitCode !== null) throw Error(`Browser exited early: ${child.exitCode}`);
      browser = await chromium.connectOverCDP('http://127.0.0.1:18115');
      const session = await browser.newBrowserCDPSession();
      const command = await session.send('Browser.getBrowserCommandLine');
      assert(command.arguments.includes(`--user-data-dir=${profile}`));
      return browser.contexts()[0];
    } catch (error) {
      if (child.exitCode !== null) throw error;
      await sleep(250);
    }
  }
  throw Error('Browser did not expose its owned profile');
}
async function stop() {
  const exited = once(child, 'exit');
  if (graceful) await browser.newBrowserCDPSession().then(session => session.send('Browser.close'));
  else child.kill();
  await exited;
  browser = undefined;
}
try {
  let context = await launch();
  let page = await context.newPage();
  await page.goto(origin);
  if (indexedDb) {
    await page.evaluate(async ([k, value]) => {
      const db = await new Promise((resolve, reject) => {
        const request = indexedDB.open('deeplingo-v6b1cr-probe', 1);
        request.onupgradeneeded = () => request.result.createObjectStore('pending');
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
      await new Promise((resolve, reject) => {
        const transaction = db.transaction('pending', 'readwrite', { durability: 'strict' });
        transaction.objectStore('pending').put(value, k);
        transaction.oncomplete = resolve;
        transaction.onerror = () => reject(transaction.error);
        transaction.onabort = () => reject(transaction.error);
      });
      db.close();
    }, [key, sentinel]);
  } else {
    await page.evaluate(([k, value]) => localStorage.setItem(k, value), [key, sentinel]);
    assert.equal(await page.evaluate(k => localStorage.getItem(k), key), sentinel);
  }
  if (delay) await sleep(delay);
  const firstPid = child.pid;
  await stop();
  context = await launch();
  page = await context.newPage();
  await page.goto(origin);
  const restored = indexedDb ? await page.evaluate(async k => {
    const db = await new Promise((resolve, reject) => {
      const request = indexedDB.open('deeplingo-v6b1cr-probe', 1);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    const value = await new Promise((resolve, reject) => {
      const request = db.transaction('pending', 'readonly').objectStore('pending').get(k);
      request.onsuccess = () => resolve(request.result ?? null);
      request.onerror = () => reject(request.error);
    });
    db.close();
    return value;
  }, key) : await page.evaluate(k => localStorage.getItem(k), key);
  console.log(JSON.stringify({ origin, firstPid, secondPid: child.pid, processChanged: firstPid !== child.pid, sameProfile: true, graceful, indexedDb, delay, sentinelRestored: restored === sentinel, profile }));
  if (restored !== sentinel) process.exitCode = 1;
} finally {
  if (child && child.exitCode === null) await stop();
  server.close();
}
