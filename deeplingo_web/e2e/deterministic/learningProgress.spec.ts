import { expect, test } from "@playwright/test";

const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const WORD = id(1), VIDEO = id(2), OTHER_VIDEO = id(9);
for (const scenario of [{ language: "en", width: 1280 }, { language: "zh", width: 390 }]) {
  test(`L4 ${scenario.language}: current word stages, paged video history and pending results`, async ({ page }, info) => {
    await page.setViewportSize({ width: scenario.width, height: 900 });
    let completed = false, writes = 0;
    const errors: string[] = [], unexpected: string[] = [];
    const historyRequests: { language: string | null; video: string | null; cursor: string | null }[] = [];
    const word = (language: string) => language === "zh" ? "分享" : "share";
    const title = (language: string) => language === "zh" ? "从真实内容学习语言：很长的视频标题用来检查窄屏布局" : "Learning from a real video";
    const video = (language: string) => ({ library_item_id: language === scenario.language ? VIDEO : OTHER_VIDEO,
      video_id: id(language === scenario.language ? 20 : 21), title: title(language), language_code: language,
      thumbnail_url: null, duration_ms: 4000, source: "youtube", processing_status: "ready", learning_status: "ready",
      learning_object_count: 1, learning_prepared_language_code: "vi", added_at: "2026-10-27T00:00:00Z", failure: null });
    const session = (language: string, n: number, status: string, source: string | null, used: boolean) => ({
      session_id: id(n), language_code: language, library_item_id: source, occurred_at: "2026-10-27T10:00:00Z", status,
      targets: [{ concept_id: WORD, text: word(language) }], events: used ? [{ concept_id: WORD, text: word(language), kind: "framed_use" }] : [],
      transcript: "private diagnostic must not be rendered",
    });
    page.on("pageerror", error => errors.push(error.name));
    await page.addInitScript(() => localStorage.setItem("sb-ci-dummy-auth-token", JSON.stringify({
      access_token: "l4.dummy.jwt", token_type: "bearer", refresh_token: "dummy-refresh", expires_in: 3600,
      expires_at: Math.floor(Date.now() / 1000) + 3600, user: { id: "l4-ci-user", aud: "authenticated", role: "authenticated",
        email: "l4@ci.invalid", app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" },
    })));
    await page.route("**/*", route => {
      const request = route.request(), url = new URL(request.url()), path = url.pathname;
      if (path.startsWith("/api/v1/v3/")) {
        expect(request.headers().authorization).toBe("Bearer l4.dummy.jwt");
        if (request.method() !== "GET") { writes++; return route.abort(); }
        expect(url.searchParams.has("user_id")).toBe(false);
        let body: unknown;
        if (path.endsWith("/learner/me/language-profile")) body = { learning_language: scenario.language, support_language: "vi", is_complete: true };
        else if (path.endsWith("/learner/me/library/videos")) body = [video(scenario.language), video(scenario.language === "en" ? "zh" : "en")];
        else if (path.endsWith("/learner/me/video-coverage") || path.endsWith("/learner/me/vocabulary-estimate")) body = [];
        else if (path.endsWith("/learner/me/activity-calendar")) body = {
          days: [{ date: "2026-10-27", attempts: 2 }], active_days: 1, current_streak_days: 1,
        };
        else if (path.endsWith("/learner/me/words")) {
          const language = url.searchParams.get("language_code")!;
          body = { words: [{ concept_id: WORD, language_code: language, text: word(language), kind: "vocabulary", gloss: "to share",
            list: "saved", saved: true, save_source: "occurrence", status: "backlog", rung: completed ? 3 : 0 }], summary: null };
        } else if (path.endsWith("/learner/me/speaking-sessions")) {
          const language = url.searchParams.get("language_code")!, cursor = url.searchParams.get("cursor"), source = url.searchParams.get("library_item_id");
          historyRequests.push({ language, cursor, video: source });
          expect(url.searchParams.get("limit")).toBe("20");
          body = cursor ? { sessions: [session(language, 5, "failed", null, false)], next_cursor: null }
            : { sessions: [session(language, 3, completed ? "completed" : "processing", language === scenario.language ? VIDEO : OTHER_VIDEO, completed),
              session(language, 4, "completed", language === scenario.language ? VIDEO : OTHER_VIDEO, false)], next_cursor: "older_cursor" };
        } else { unexpected.push(path); return route.abort(); }
        return route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
      }
      if (url.origin === "http://localhost:5173") return route.continue();
      unexpected.push(url.origin); return route.abort();
    });
    await page.goto("/library");
    await page.getByRole("navigation", { name: "Primary" }).getByRole("link", { name: "Progress", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Learning progress", exact: true })).toBeVisible();
    const stages = page.getByRole("definition");
    await expect(page.getByLabel("Word stages", { exact: true })).toContainText("Seen");
    await expect(page.getByText("Reviewing saved word use…", { exact: true })).toBeVisible();
    await expect(page.getByText("No reliable word use was confirmed in this session.", { exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    completed = true;
    await expect(page.getByText(/Used with support/)).toBeVisible({ timeout: 10000 });
    await expect(stages.nth(3)).toHaveText("1");
    await page.getByRole("button", { name: "Load older sessions", exact: true }).click();
    await expect(page.getByText("This speaking update could not be completed. You can continue practising.", { exact: true })).toBeVisible();
    expect(historyRequests.some(x => x.cursor === "older_cursor")).toBe(true);
    await page.getByRole("combobox", { name: "History for video" }).selectOption(VIDEO);
    await expect(page.getByText("This speaking update could not be completed. You can continue practising.", { exact: true })).toHaveCount(0);
    expect(historyRequests.at(-1)).toMatchObject({ language: scenario.language, video: VIDEO, cursor: null });
    await expect(page.getByRole("link", { name: "Watch this video" }).first()).toHaveAttribute("href", `/library/videos/${VIDEO}/watch`);
    await expect(page.getByRole("link", { name: "Practise with your agent", exact: true })).toHaveCount(0);
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: info.outputPath("learning-progress.png"), fullPage: true, animations: "disabled" });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.reload();
    await expect(page.getByRole("definition").nth(3)).toHaveText("1");
    await expect(page.getByRole("combobox", { name: "History for video" })).toHaveValue(VIDEO);
    const other = scenario.language === "en" ? "zh" : "en";
    await page.getByRole("combobox", { name: "Learning language" }).selectOption(other);
    await expect(page.getByRole("combobox", { name: "History for video" })).toHaveValue("");
    await expect(page.getByRole("heading", { name: title(other) }).first()).toBeVisible();
    expect(historyRequests.at(-1)).toMatchObject({ language: other, video: null, cursor: null });
    await expect(page.getByText("private diagnostic must not be rendered")).toHaveCount(0);
    expect(errors).toEqual([]); expect(unexpected).toEqual([]); expect(writes).toBe(0);
  });
}

test("L4 same SPA sign-out isolates history, word stages and delayed prior-user responses", async ({ page }) => {
  const session = (owner: string) => ({ access_token: `${owner}.dummy.jwt`, token_type: "bearer", refresh_token: `${owner}-refresh`,
    expires_in: 3600, expires_at: Math.floor(Date.now() / 1000) + 3600,
    user: { id: owner === "A" ? id(50) : id(51), aud: "authenticated", role: "authenticated", email: `${owner}@ci.invalid`,
      app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" } });
  await page.addInitScript(value => localStorage.setItem("sb-ci-dummy-auth-token", JSON.stringify(value)), session("A"));
  let holdA = false, heldA = false, releaseA: (() => void) | undefined, writes = 0;
  const errors: string[] = [], unexpected: string[] = [];
  page.on("pageerror", error => errors.push(error.name));
  await page.route("**/*", async route => {
    const request = route.request(), url = new URL(request.url()), path = url.pathname;
    if (path.startsWith("/auth/v1/")) {
      if (path.endsWith("/logout")) return route.fulfill({ status: 204 });
      if (path.endsWith("/token")) return route.fulfill({ contentType: "application/json", body: JSON.stringify(session("B")) });
      if (path.endsWith("/user")) return route.fulfill({ contentType: "application/json", body: JSON.stringify(session("B").user) });
    }
    if (path.startsWith("/api/v1/v3/")) {
      if (request.method() !== "GET") { writes++; return route.abort(); }
      const owner = request.headers().authorization === "Bearer B.dummy.jwt" ? "B" : "A";
      const source = owner === "A" ? VIDEO : OTHER_VIDEO;
      let body: unknown;
      if (path.endsWith("/languages")) body = [{ code: "en", name_en: "English", name_native: "English", script: "Latin", is_active: true, display_order: 1 }, { code: "vi", name_en: "Vietnamese", name_native: "Vietnamese", script: "Latin", is_active: true, display_order: 2 }];
      else if (path.endsWith("/learner/me/language-profile")) body = { learning_language: "en", support_language: "vi", is_complete: true };
      else if (path.endsWith("/learner/me/words")) body = { words: [{ concept_id: owner === "A" ? WORD : id(30), language_code: "en", text: `${owner} private word`,
        kind: "vocabulary", gloss: null, list: "saved", saved: true, save_source: "occurrence", status: "backlog", rung: owner === "A" ? 3 : 0 }], summary: null };
      else if (path.endsWith("/learner/me/library/videos")) body = [{ library_item_id: source, video_id: source, title: `${owner} private video`, thumbnail_url: null,
        language_code: "en", duration_ms: 4000, source: "youtube", processing_status: "ready", learning_status: "ready", learning_object_count: 1,
        learning_prepared_language_code: "vi", added_at: "2026-10-27T00:00:00Z", failure: null }];
      else if (path.endsWith("/learner/me/speaking-sessions")) {
        body = { sessions: [{ session_id: owner === "A" ? id(40) : id(41), language_code: "en", library_item_id: source,
          occurred_at: "2026-10-27T10:00:00Z", status: "completed", targets: [{ concept_id: owner === "A" ? WORD : id(30), text: `${owner} private word` }], events: [] }], next_cursor: null };
        if (owner === "A" && holdA) { heldA = true; await new Promise<void>(resolve => { releaseA = resolve; }); }
      } else if (["/learner/me/activity-calendar", "/learner/me/quick-review", "/learner/me/continue-learning", "/learner/me/video-coverage", "/learner/me/vocabulary-estimate", "/learner/me/plan"].some(p => path.endsWith(p))) {
        return route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
      } else { unexpected.push(path); return route.abort(); }
      // A's browser request is expected to be aborted on sign-out.
      try { return await route.fulfill({ contentType: "application/json", body: JSON.stringify(body) }); } catch { return; }
    }
    if (url.origin === "http://localhost:5173") return route.continue();
    unexpected.push(url.origin); return route.abort();
  });
  await page.goto("/learning-progress");
  await expect(page.getByRole("heading", { name: "A private video" })).toBeVisible();
  holdA = true;
  await page.getByRole("button", { name: "Refresh progress", exact: true }).click();
  await expect.poll(() => heldA).toBe(true);
  await page.getByRole("button", { name: "Account menu", exact: true }).click();
  await page.getByRole("menuitem", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("button", { name: "Sign in", exact: true })).toBeVisible();
  await page.locator("#email").fill("B@ci.invalid"); await page.locator("#password").fill("synthetic-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click(); await page.waitForURL("**/home");
  await page.evaluate(() => { history.pushState({}, "", "/learning-progress"); dispatchEvent(new PopStateEvent("popstate")); });
  await expect(page.getByRole("heading", { name: "B private video" })).toBeVisible();
  releaseA?.();
  await page.getByRole("button", { name: "Refresh progress", exact: true }).click();
  await expect(page.getByRole("heading", { name: "B private video" })).toBeVisible();
  await expect(page.getByText(/A private/)).toHaveCount(0);
  await expect(page.getByRole("definition").nth(0)).toHaveText("1");
  await expect(page.getByRole("definition").nth(3)).toHaveText("0");
  expect(writes).toBe(0); expect(errors).toEqual([]); expect(unexpected).toEqual([]);
});
