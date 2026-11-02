import { expect, test } from "@playwright/test";
import { reportPayload, sessionPayload } from "../../src/test/speakingFixtures";

test.use({ permissions: ["microphone"], launchOptions: { args: [
  "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required",
] } });

for (const width of [390, 1440]) {
  test(`JAM stays inside Agent from an old link through pronunciation feedback, ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme: width === 390 ? "light" : "dark", reducedMotion: "reduce" });
    const errors: string[] = [], unexpected: string[] = [];
    let starts = 0, chunks = 0, reports = 0;
    page.on("pageerror", error => errors.push(error.name));
    await page.addInitScript(() => {
      localStorage.setItem("sb-ci-dummy-auth-token", JSON.stringify({ access_token: "jam-dummy.header.token",
        token_type: "bearer", refresh_token: "dummy-refresh", expires_in: 3600, expires_at: Math.floor(Date.now() / 1000) + 3600,
        user: { id: "jam-ci-user", aud: "authenticated", role: "authenticated", email: "jam@ci.invalid",
          app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" } }));
      const probe = window as unknown as { jamTracks: MediaStreamTrack[] };
      probe.jamTracks = [];
      const capture = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      navigator.mediaDevices.getUserMedia = async options => {
        const stream = await capture(options);
        probe.jamTracks.push(...stream.getTracks());
        return stream;
      };
    });
    await page.route("**/*", route => {
      const url = new URL(route.request().url());
      const json = (body: unknown) => route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
      if (url.pathname.startsWith("/api/")) {
        expect(route.request().headers().authorization).toBe("Bearer jam-dummy.header.token");
        if (url.pathname.endsWith("/learner/me/language-profile")) return json({ learning_language: "en", support_language: "vi", is_complete: true });
        if (url.pathname.endsWith("/jam/topics")) return json({ topics: [{ id: "nature-season", category: "nature", title: "Mùa bạn thích nhất" }] });
        if (url.pathname.endsWith("/jam/sessions")) {
          expect(route.request().postDataJSON()).toEqual({ topic_id: "nature-season" });
          starts++; return json(sessionPayload);
        }
        if (url.pathname.endsWith("/jam/live") || url.pathname.endsWith("/jam/report")) {
          const payload = route.request().postDataBuffer()!;
          expect(payload.length).toBeGreaterThan(512);
          expect(payload.includes(Buffer.from('name="audio"'))).toBe(true);
          expect(payload.includes(Buffer.from('name="ticket"'))).toBe(true);
          if (url.pathname.endsWith("/jam/live")) {
            chunks++; return json({ sequence: chunks - 1, text: "My favourite season is autumn", used_hint_ids: [], suggested_hint_ids: ["h-prefer"] });
          }
          reports++; return json(reportPayload);
        }
        unexpected.push(url.pathname); return route.abort();
      }
      if (url.origin === "http://localhost:5173" || url.protocol === "blob:") return route.continue();
      unexpected.push(url.origin); return route.abort();
    });
    await page.goto("/speaking/jam?entry=home");
    await expect(page).toHaveURL(/\/agent\?entry=home&mode=voice&practice=jam$/);
    const mode = page.getByRole("link", { name: "Speak for one minute", exact: true });
    await expect(mode).toHaveAttribute("aria-current", "page");
    await expect(page.getByRole("navigation", { name: "Primary" })).not.toBeVisible();
    await expect(page.getByRole("link", { name: "Back home" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Mùa bạn thích nhất" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: info.outputPath("jam-picker.png") });
    await page.getByRole("button", { name: "Mùa bạn thích nhất" }).click();
    const begin = page.getByRole("button", { name: "Start speaking (60s)" });
    await expect(begin).toBeVisible();
    await mode.click();
    await expect(begin).toBeVisible();
    expect(starts).toBe(1);
    expect(await page.evaluate(() => (window as unknown as { jamTracks: MediaStreamTrack[] }).jamTracks.length)).toBe(0);
    await begin.click();
    await expect(page.getByRole("timer")).toHaveText("60s", { timeout: 10_000 });
    await page.getByRole("button", { name: "Hint", exact: true }).click();
    await expect(page.getByText("What is one example you could describe?")).toBeVisible();
    await expect(page.getByText("My favourite season is autumn")).toHaveCount(0);
    expect(chunks).toBe(0);
    await page.getByRole("button", { name: "Finish", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Pronunciation", exact: true })).toBeVisible();
    await expect(page.getByText("Bạn nói rất tự nhiên.")).toBeVisible();
    expect(reports).toBe(1); expect(chunks).toBe(0);
    await expect.poll(() => page.evaluate(() => (window as unknown as { jamTracks: MediaStreamTrack[] }).jamTracks.every(track => track.readyState === "ended"))).toBe(true);
    await expect(mode).toHaveAttribute("aria-current", "page");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    expect(unexpected).toEqual([]); expect(errors).toEqual([]);
    await page.screenshot({ path: info.outputPath("jam-report.png") });
  });
}
