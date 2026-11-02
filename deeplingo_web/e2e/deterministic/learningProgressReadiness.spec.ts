import { expect, test } from "@playwright/test";

const id = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const VIDEO = id(1), WORD = id(2);

for (const scenario of [{ language: "en", width: 1280 }, { language: "zh", width: 390 }]) {
  test(`L4 ${scenario.language}: delayed video names preserve the filter across reload`, async ({ page }) => {
    await page.setViewportSize({ width: scenario.width, height: 900 });
    const title = scenario.language === "zh" ? "中文视频：筛选历史" : "History for my video";
    const video = { library_item_id: VIDEO, video_id: id(20), title, language_code: scenario.language,
      thumbnail_url: null, duration_ms: 4000, source: "youtube", processing_status: "ready", learning_status: "ready",
      learning_object_count: 1, learning_prepared_language_code: "vi", added_at: "2026-10-27T00:00:00Z", failure: null };
    const session = (n: number, source: string | null) => ({ session_id: id(n), language_code: scenario.language,
      library_item_id: source, occurred_at: "2026-10-27T10:00:00Z", status: "completed",
      targets: [{ concept_id: WORD, text: "synthetic target" }], events: [] });
    let cold = false, libraryHeld = false, writes = 0, releaseLibrary: (() => void) | undefined;
    const libraryGate = new Promise<void>(resolve => { releaseLibrary = resolve; });
    const historySelectors: (string | null)[] = [], errors: string[] = [], unexpected: string[] = [];
    page.on("pageerror", error => errors.push(error.name));
    await page.addInitScript(() => localStorage.setItem("sb-ci-dummy-auth-token", JSON.stringify({
      access_token: "readiness.dummy.jwt", token_type: "bearer", refresh_token: "dummy-refresh", expires_in: 3600,
      expires_at: Math.floor(Date.now() / 1000) + 3600, user: { id: "readiness-user", aud: "authenticated", role: "authenticated",
        email: "readiness@ci.invalid", app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" },
    })));
    await page.route("**/*", async route => {
      const request = route.request(), url = new URL(request.url()), path = url.pathname;
      if (path.startsWith("/api/v1/v3/")) {
        if (request.method() !== "GET") { writes++; return route.abort(); }
        expect(request.headers().authorization).toBe("Bearer readiness.dummy.jwt");
        let body: unknown;
        if (path.endsWith("/language-profile")) body = { learning_language: scenario.language, support_language: "vi", is_complete: true };
        else if (path.endsWith("/library/videos")) {
          if (cold) { libraryHeld = true; await libraryGate; }
          body = [video];
        } else if (path.endsWith("/video-coverage") || path.endsWith("/vocabulary-estimate")) body = [];
        else if (path.endsWith("/activity-calendar")) body = {
          days: [{ date: "2026-10-27", attempts: 2 }], active_days: 1, current_streak_days: 1,
        };
        else if (path.endsWith("/words")) body = { words: [], summary: null };
        else if (path.endsWith("/speaking-sessions")) {
          const selected = url.searchParams.get("library_item_id"); historySelectors.push(selected);
          body = { sessions: selected ? [session(3, VIDEO)] : [session(3, VIDEO), session(4, null)], next_cursor: null };
        } else { unexpected.push(path); return route.abort(); }
        return route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
      }
      if (url.origin === "http://localhost:5173") return route.continue();
      unexpected.push(url.origin); return route.abort();
    });
    try {
      await page.goto("/library");
      await page.getByRole("navigation", { name: "Primary" }).getByRole("link", { name: "Progress", exact: true }).click();
      const history = page.getByRole("region", { name: "Speaking history", exact: true });
      const select = page.getByRole("combobox", { name: "History for video" });
      await expect(history.getByRole("heading", { name: "Speaking practice", exact: true })).toBeVisible();
      await select.selectOption(VIDEO);
      await expect(history.getByRole("heading", { name: title, exact: true })).toBeVisible();
      await expect(history.getByRole("heading", { name: "Speaking practice", exact: true })).toHaveCount(0);

      // Hold metadata deterministically, without sleeps or a larger assertion timeout.
      cold = true; historySelectors.length = 0;
      const libraryReady = page.waitForResponse(response =>
        new URL(response.url()).pathname === "/api/v1/v3/learner/me/library/videos" && response.status() === 200);
      await page.reload();
      await expect.poll(() => libraryHeld).toBe(true);
      await expect(history.getByText("No reliable word use was confirmed in this session.", { exact: true })).toBeVisible();
      expect(new URL(page.url()).searchParams.get("video")).toBe(VIDEO);
      expect(historySelectors).toEqual([VIDEO]);
      await expect(history.getByRole("heading", { name: "Speaking practice", exact: true })).toHaveCount(0);
      await expect(history.getByRole("link", { name: "Watch this video", exact: true })).toHaveCount(0);

      releaseLibrary?.(); await libraryReady;
      await expect(select).toHaveValue(VIDEO);
      await expect(history.getByRole("heading", { name: title, exact: true })).toBeVisible();
      await expect(history.getByRole("link", { name: "Watch this video", exact: true })).toHaveAttribute("href", `/library/videos/${VIDEO}/watch`);
      await expect(history.getByRole("heading", { name: "Speaking practice", exact: true })).toHaveCount(0);
      expect(new URL(page.url()).searchParams.get("video")).toBe(VIDEO);
      expect(historySelectors).toEqual([VIDEO]);
      expect(writes).toBe(0); expect(errors).toEqual([]); expect(unexpected).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    } finally { releaseLibrary?.(); }
  });
}
