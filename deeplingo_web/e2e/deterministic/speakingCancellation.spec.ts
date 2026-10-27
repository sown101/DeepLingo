import { expect, test } from "@playwright/test";

test.use({ permissions: ["microphone"], launchOptions: { args: [
  "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required",
] } });
const ITEM = "11111111-1111-4111-8111-111111111111", CONCEPT = "22222222-2222-4222-8222-222222222222";
type CaptureProbe = { requests: number; tracks: MediaStreamTrack[]; grant: () => Promise<void> };

for (const scenario of [{ language: "en", word: "share", width: 1280, leave: false },
  { language: "zh", word: "分享", width: 390, leave: true }]) {
  test(`cancel ${scenario.language} speaking before delayed microphone grant`, async ({ page }) => {
    await page.setViewportSize({ width: scenario.width, height: 900 });
    const unexpected: string[] = [], errors: string[] = []; let sockets = 0;
    page.on("pageerror", error => errors.push(error.name));
    await page.addInitScript(() => {
      localStorage.setItem("sb-ci-dummy-auth-token", JSON.stringify({
        access_token: "dummy.cancellation.token", refresh_token: "dummy-refresh", token_type: "bearer",
        expires_at: Math.floor(Date.now() / 1000) + 3600, expires_in: 3600,
        user: { id: "cancellation-ci-user", aud: "authenticated", role: "authenticated", email: "cancel@ci.invalid",
          app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" },
      }));
      const native = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      let grant!: () => Promise<void>;
      const probe: CaptureProbe = { requests: 0, tracks: [], grant: async () => { await grant(); } };
      (window as unknown as { captureProbe: CaptureProbe }).captureProbe = probe;
      navigator.mediaDevices.getUserMedia = (constraints) => {
        probe.requests++;
        return new Promise((resolve, reject) => {
          grant = async () => {
            try { const stream = await native(constraints); probe.tracks = stream.getTracks(); resolve(stream); }
            catch (error) { reject(error); }
          };
        });
      };
    });
    await page.route("**/*", route => {
      const request = route.request(), url = new URL(request.url()), path = url.pathname;
      if (path.startsWith("/api/v1/v3/")) {
        let body: unknown;
        if (request.method() !== "GET") { unexpected.push(request.method() + " " + path); return route.abort(); }
        if (path.endsWith("/learner/me/language-profile")) body = { learning_language: scenario.language, support_language: "vi", is_complete: true };
        else if (path.endsWith("/learner/me/words")) {
          expect(url.searchParams.get("library_item_id")).toBe(ITEM);
          body = { words: [{ concept_id: CONCEPT, language_code: scenario.language, text: scenario.word, kind: "vocabulary", gloss: "to share",
            list: "saved", saved: true, save_source: "occurrence", status: "backlog", rung: 0 }], summary: null };
        } else if (path.endsWith("/learner/me/library/videos")) body = [];
        else { unexpected.push(path); return route.abort(); }
        return route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
      }
      if (url.origin === "http://localhost:5173" || url.protocol === "blob:") return route.continue();
      unexpected.push(url.origin); return route.abort();
    });
    await page.routeWebSocket("**/learner/me/companion/realtime", socket => { sockets++; socket.close(); });
    await page.goto(`http://localhost:5173/companion/speak?entry=video&scope=video&item=${ITEM}`);
    await page.getByRole("checkbox", { name: new RegExp("^" + scenario.word) }).check();
    await page.getByRole("checkbox", { name: /I agree to stream/ }).check();
    await page.getByRole("button", { name: "Continue to speaking", exact: true }).click();
    await page.getByRole("button", { name: "Start", exact: true }).click();
    await expect.poll(() => page.evaluate(() => (window as unknown as { captureProbe: CaptureProbe }).captureProbe.requests)).toBe(1);
    if (scenario.leave) {
      await page.getByRole("navigation", { name: "Primary" }).getByRole("link", { name: "Library", exact: true }).click();
      await expect(page.getByRole("heading", { name: "Library", exact: true })).toBeVisible();
    } else {
      await page.getByRole("button", { name: "Choose other words", exact: true }).click();
      await expect(page.getByRole("checkbox", { name: /I agree to stream/ })).not.toBeChecked();
      await expect(page.getByRole("button", { name: "Continue to speaking", exact: true })).toBeDisabled();
    }
    await page.evaluate(() => (window as unknown as { captureProbe: CaptureProbe }).captureProbe.grant());
    await expect.poll(() => page.evaluate(() => {
      const { tracks } = (window as unknown as { captureProbe: CaptureProbe }).captureProbe;
      return tracks.length > 0 && tracks.every(track => track.readyState === "ended");
    })).toBe(true);
    expect(sockets).toBe(0); expect(unexpected).toEqual([]); expect(errors).toEqual([]);
  });
}
