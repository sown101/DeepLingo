import { expect, test, type Page } from "@playwright/test";

// The one Tata screen when live voice is refused: the same stage goes on typed through the text channel, with the
// microphone disabled and its reason. The transcript scrolls above the controls, which stay on screen.
test.use({ permissions: ["microphone"], launchOptions: { args: [
  "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
] } });

/** Every visible session control is on screen and is the element under its own centre (nothing covers it). */
async function controlsReachable(page: Page) {
  for (const button of await page.locator(".agent-bottom-bar button:visible").all()) {
    expect(await button.evaluate(element => {
      const box = element.getBoundingClientRect();
      return box.top >= 0 && box.bottom <= innerHeight && box.left >= 0 && box.right <= innerWidth
        && element.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2));
    })).toBe(true);
  }
}

for (const [width, height] of [[320, 568], [390, 844], [1440, 900]]) {
  test(`typed turns after Live is refused keep the transcript above the controls at ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height });
    await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
    const unexpected: string[] = [], errors: string[] = [], sessions: unknown[] = [];
    let turns = 0, finishes = 0;
    page.on("pageerror", error => errors.push(error.name));
    await page.addInitScript(() => {
      localStorage.setItem("deeplingo.ui_language", "vi");
      localStorage.setItem("sb-ci-dummy-auth-token", JSON.stringify({
        access_token: "typed-dummy.header.token", token_type: "bearer", refresh_token: "dummy-refresh",
        expires_in: 3600, expires_at: Math.floor(Date.now() / 1000) + 3600,
        user: { id: "typed-ci-user", aud: "authenticated", role: "authenticated", email: "typed@ci.invalid",
          app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" },
      }));
    });
    const turn = () => ({
      session_ticket: `signed.ticket-${turns}`, expires_at: "2099-01-01T00:00:00Z",
      turn: turns, max_turns: 30, finished: false, language_code: "en", support_language_code: "vi",
      entry: "home", library_item_id: null, topic: "School",
      learner_transcript: turns ? `I read a book at school. This is my answer ${turns}.` : null,
      reply: `Tell me about a book you enjoyed reading at school. What did you like about it? Question ${turns}.`,
      reply_support: "Hãy kể về một cuốn sách bạn thích đọc ở trường. Bạn thích điều gì ở nó?",
      hints: { question: "Which book did you read?", items: [], frame: null, model_sentence: null },
      correction: null, used_items: [], next: "continue", audio: null, audio_status: "unavailable",
      looked_up: [], follow_ups: [], practice_suggestion: null,
    });
    await page.route("**/*", route => {
      const url = new URL(route.request().url());
      const json = (body: unknown) => route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
      if (url.pathname.endsWith("/learner/me/language-profile")) return json({ learning_language: "en", support_language: "vi", is_complete: true });
      if (url.pathname.endsWith("/learner/me/agent/consent")) return json({ status: "granted", decided_at: "2026-11-06T00:00:00Z" });
      if (url.pathname.endsWith("/learner/me/agent/study-requests")) return json({ items: [] });
      if (url.pathname.endsWith("/learner/me/agent/transcripts/consent")) return json({ status: "revoked", decided_at: "2026-11-07T00:00:00Z", active: false });
      if (url.pathname.endsWith("/learner/me/words")) return json({ words: [], summary: null });
      if (url.pathname.endsWith("/learner/me/lists")) return json([]);
      if (url.pathname.endsWith("/learner/me/companion/sessions")) { sessions.push(route.request().postDataJSON()); return json(turn()); }
      if (url.pathname.endsWith("/learner/me/companion/turns/stream")) {
        expect(route.request().headers()["content-type"]).toContain("multipart/form-data");
        turns++;
        return route.fulfill({ contentType: "application/x-ndjson",
          body: JSON.stringify({ type: "turn", turn: turn() }) + "\n" + JSON.stringify({ type: "done" }) + "\n" });
      }
      if (url.pathname.endsWith("/learner/me/companion/finish")) { finishes++; return json({}); }
      if (url.origin === "http://localhost:5173" && !url.pathname.startsWith("/api/")) return route.continue();
      unexpected.push(url.pathname); return route.abort();
    });
    // Live voice is refused: the same Agent screen goes on typed, without any choice asked of the learner.
    await page.routeWebSocket("**/learner/me/companion/realtime", socket => socket.onMessage(raw => {
      if (typeof raw === "string" && JSON.parse(raw).type === "start") {
        socket.send(JSON.stringify({ type: "error", code: "realtime_unavailable", message: "unavailable" }));
        void socket.close({ code: 1011 });
      }
    }));
    await page.goto("/agent?entry=home");
    const answer = page.getByRole("textbox", { name: "Gõ điều bạn muốn nói", exact: true });
    await expect(answer).toBeVisible();
    await expect(page.getByText("Chưa nói được lúc này. Bạn vẫn gõ được.", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Không dùng được micro", exact: true })).toBeDisabled();
    expect(sessions).toEqual([{ entry: "home" }]);
    const feed = page.locator(".agent-chat-feed"), bar = page.locator(".agent-bottom-bar");
    async function checkLayout() {
      const feedBox = (await feed.boundingBox())!, barBox = (await bar.boundingBox())!;
      expect(feedBox.y + feedBox.height).toBeLessThanOrEqual(barBox.y + 1);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await controlsReachable(page);
    }
    await checkLayout();
    await page.screenshot({ path: info.outputPath("typed-start.png") });
    for (let index = 0; index < 6; index++) {
      await answer.fill(`I read a book at school. This is my answer ${index + 1}.`);
      await page.getByRole("button", { name: "Gửi", exact: true }).click();
      await expect.poll(() => turns).toBe(index + 1);
      await expect(answer).toHaveValue("");
    }
    await expect(page.locator(".bubble.learner")).toHaveCount(6);
    await expect.poll(() => page.locator(".bubble.companion").last().evaluate(element => {
      const box = element.getBoundingClientRect();
      const scroller = element.closest(".agent-chat-feed")!.getBoundingClientRect();
      // The end of the newest reply is in view (on a 568px phone the whole reply may be taller than the feed).
      return box.bottom > scroller.top && box.bottom <= scroller.bottom + 1;
    })).toBe(true);
    await page.getByRole("button", { name: "Cần gợi ý?", exact: true }).click();
    await expect(page.getByText("Which book did you read?", { exact: true })).toBeVisible();
    await checkLayout();
    expect(await feed.evaluate(element => element.scrollHeight > element.clientHeight)).toBe(true);
    await page.screenshot({ path: info.outputPath("typed-history.png") });
    await page.getByRole("button", { name: "Kết thúc", exact: true }).click();
    await expect(page.getByRole("button", { name: "Bắt đầu lại", exact: true })).toBeVisible();
    expect(finishes).toBe(1);
    expect(unexpected).toEqual([]);
    expect(errors).toEqual([]);
  });
}
