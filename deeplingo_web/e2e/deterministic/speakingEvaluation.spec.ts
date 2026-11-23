import { expect, test } from "@playwright/test";
import { progressBody } from "./progressFixture";

// FR-3.10: the evaluation of a speaking session by criteria, after a voice conversation and as a trend on Progress.
// Synthetic Auth/API/WebSocket only; the microphone is Chromium's fake device. SHOTS, when set, saves screenshots there.
test.use({ permissions: ["microphone"], launchOptions: { args: [
  "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required",
] } });

const SESSION = "33333333-3333-4333-8333-333333333333";
const API = "/api/v1/v3/learner/me";
const EVALUATION = {
  session_id: SESSION, status: "completed",
  summary: "Bạn trò chuyện tự nhiên về chuyến đi biển. Còn vài lỗi về thì quá khứ.",
  next_step: "Luyện thì quá khứ đơn khi kể chuyện.",
  criteria: {
    pronunciation: { score: 3, value: 78.8 }, fluency: { score: 3, value: 68.8 },
    grammar: { score: 3, comment: "Bạn cần chia động từ ở thì quá khứ khi kể chuyện." },
    vocabulary: { score: 4, comment: "Bạn dùng từ hợp chủ đề như hải sản, bãi biển." },
    interaction: { score: 4, comment: "Bạn trả lời đủ ý và còn hỏi lại." },
    independence: { score: 3, value: 0.25 },
  },
};

async function signIn(page: import("@playwright/test").Page) {
  await page.addInitScript(() => {
    localStorage.setItem("deeplingo.ui_language", "vi");
    localStorage.setItem("sb-ci-dummy-auth-token", JSON.stringify({
      access_token: "eval-dummy.header.token", token_type: "bearer", refresh_token: "dummy-refresh", expires_in: 3600,
      expires_at: Math.floor(Date.now() / 1000) + 3600, user: { id: "eval-ci-user", aud: "authenticated", role: "authenticated",
        email: "eval@ci.invalid", app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" },
    }));
  });
}

for (const width of [390, 1280]) {
  test(`a voice conversation ends with its evaluation by criteria at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    const unexpected: string[] = [], errors: string[] = [];
    let reads = 0;
    page.on("pageerror", error => errors.push(error.name));
    await signIn(page);
    await page.route("**/*", route => {
      const url = new URL(route.request().url());
      const json = (body: unknown) => route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
      if (url.pathname.endsWith("/learner/me/language-profile")) return json({ learning_language: "en", support_language: "vi", is_complete: true });
      if (url.pathname.endsWith("/learner/me/agent/consent")) return json({ status: "granted", decided_at: "2026-10-29T10:00:00Z" });
      if (url.pathname.endsWith("/learner/me/agent/study-requests")) return json({ items: [] });
      if (url.pathname.endsWith("/learner/me/agent/transcripts/consent")) return json({ status: "revoked", decided_at: "2026-11-07T10:00:00Z", active: false });
      if (url.pathname.endsWith("/learner/me/lists")) return json([]);
      if (url.pathname.endsWith("/learner/me/words")) return json({ words: [], summary: null });
      if (url.pathname === `${API}/speaking-evaluations/${SESSION}`) {
        return json(++reads === 1 ? { session_id: SESSION, status: "pending", criteria: null, summary: null, next_step: null } : EVALUATION);
      }
      if (url.origin === "http://localhost:5173" || url.protocol === "blob:") return route.continue();
      unexpected.push(url.pathname); return route.abort();
    });
    await page.routeWebSocket("**/learner/me/companion/realtime", socket => socket.onMessage(raw => {
      if (typeof raw !== "string") return;
      const message = JSON.parse(raw);
      if (message.type === "start") {
        socket.send(JSON.stringify({ type: "ready", max_seconds: 60, language_code: "en", topic: "Travel" }));
        socket.send(JSON.stringify({ type: "transcript", role: "companion", text: "What did you do last weekend?" }));
        socket.send(JSON.stringify({ type: "turn_complete" }));
      } else if (message.type === "end") {
        socket.send(JSON.stringify({ type: "ended", reason: "learner_ended", follow_ups: [],
          summary: { spoken_turns: 4, corrections: 1, hints: 1, suggestions: 0, words_to_reuse: [] },
          evaluation: { session_id: SESSION, status: "pending" } }));
        void socket.close({ code: 1000 });
      }
    }));
    await page.goto("/agent?mode=voice&entry=home");
    await expect(page.getByLabel("Bản ghi")).toContainText("last weekend");
    await page.getByRole("button", { name: "Kết thúc", exact: true }).click();
    const card = page.getByRole("region", { name: "Đánh giá buổi nói" });
    await expect(card).toContainText("Bạn trò chuyện tự nhiên");
    for (const name of ["Phát âm", "Độ trôi chảy", "Ngữ pháp", "Từ vựng", "Tương tác", "Tự lập"]) await expect(card).toContainText(name);
    await expect(card.locator("meter")).toHaveCount(6);
    await expect(card).toContainText("Điểm trung bình 78.8/100");
    await expect(card).toContainText("Nên luyện tiếp: Luyện thì quá khứ đơn khi kể chuyện.");
    expect(reads).toBeGreaterThanOrEqual(2);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    if (process.env.SHOTS) await card.screenshot({ path: `${process.env.SHOTS}/evaluation-card-${width}.png` });
    expect(unexpected).toEqual([]); expect(errors).toEqual([]);
  });
}

test("Progress draws the evaluation criteria by day", async ({ page }) => {
  await signIn(page);
  const day = (date: string, grammar: number, interaction: number) => ({ date, sessions: 1, pronunciation: 3, fluency: 2.5,
    grammar, vocabulary: 4, interaction, independence: 3 });
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    const json = (body: unknown) => route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
    if (url.pathname === `${API}/language-profile`) return json({ learning_language: "en", support_language: "vi", declared_level: null, is_complete: true });
    if (url.pathname === `${API}/progress`) return json(progressBody({
      evaluations: [day("2026-11-18", 2, 3), day("2026-11-20", 3, 3.5), day("2026-11-22", 3.5, 4)] }));
    if (url.pathname.startsWith("/api/")) return json({});
    return url.origin === "http://localhost:5173" ? route.continue() : route.abort();
  });
  await page.goto("/progress");
  const section = page.getByRole("region", { name: "Đánh giá nói" });
  await expect(section.locator(".progress-metric")).toHaveCount(6);
  await expect(section.locator(".progress-metric--criterion-grammar strong")).toHaveText("3.5");
  await expect(page.getByRole("table", { name: "Đánh giá nói theo ngày" })).toContainText("2026-11-22");
  if (process.env.SHOTS) await section.screenshot({ path: `${process.env.SHOTS}/progress-evaluation.png` });
});
