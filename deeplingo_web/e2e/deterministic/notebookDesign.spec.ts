import { expect, test, type Page } from "@playwright/test";

const API = "/api/v1/v3/learner/me";
const GROUP = "55555555-5555-4555-8555-555555555555";
const texts = ["reservation", "itinerary", "check in", "boarding pass", "layover", "sightseeing", "souvenir", "luggage", "round trip", "accommodation", "landing", "departure"];
const words = texts.map((text, index) => ({
  concept_id: `${index + 10}666666-6666-4666-8666-666666666666`, language_code: "en", text, gloss: `meaning ${index}`, kind: "word",
  list: "saved", saved: true, save_source: "manual", explicit: true, status: "active", rung: index % 2 ? 3 : 0, next_review_at: null,
}));

async function fixture(page: Page) {
  await page.addInitScript(() => {
    if (window.top !== window) return;
    localStorage.setItem("sb-ci-dummy-auth-token", JSON.stringify({
      access_token: "e2e-dummy.header.token", token_type: "bearer", refresh_token: "dummy-refresh", expires_in: 3600,
      expires_at: Math.floor(Date.now() / 1000) + 3600, user: { id: "e2e-user", aud: "authenticated", role: "authenticated",
        email: "preview@ci.invalid", app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" },
    }));
  });
  await page.route("**/*", route => {
    const url = new URL(route.request().url()), path = url.pathname;
    const json = (body: unknown) => route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
    if (path.startsWith("/api/")) {
      if (path === `${API}/language-profile`) return json({ learning_language: "en", support_language: "vi", declared_level: "B1", is_complete: true });
      if (path === `${API}/lists/${GROUP}`) return json({ id: GROUP, language_code: "en", name: "Travel", description: null, word_count: words.length, waiting_count: 0, words, waiting: [] });
      if (path === `${API}/words`) return json({ words, summary: null });
      if (path === `${API}/quick-review/skips`) return json({ concept_ids: [], words: [] });
      if (path.endsWith("/examples")) return json({ examples: [] });
      return route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
    }
    return url.origin === "http://localhost:5173" ? route.continue() : route.abort();
  });
}

for (const width of [390, 1440]) {
  test(`a closed word row keeps its actions out of reach until it is opened, ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await fixture(page);
    await page.goto(`/words/lists/${GROUP}`);
    const toggle = page.getByRole("button", { name: "Examples for reservation" });
    const remove = page.getByRole("button", { name: "Remove reservation from this notebook" });
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(remove).toHaveCount(0);
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-expanded", "true");
    await expect(remove).toBeVisible();
    await expect(page.getByText("This word has no example yet.")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await toggle.click();
    await expect(remove).toHaveCount(0);
  });
}

test("the filter thumb slides to the chosen segment", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await fixture(page);
  await page.goto(`/words/lists/${GROUP}`);
  const tabs = page.getByRole("tablist", { name: "Filter words" });
  const offset = () => tabs.evaluate(element => new DOMMatrix(getComputedStyle(element, "::before").transform).m41);
  expect(await offset()).toBe(0);
  await tabs.getByRole("tab", { name: /^Can use/ }).click();
  const chosen = await tabs.getByRole("tab", { name: /^Can use/ }).boundingBox();
  const first = await tabs.getByRole("tab", { name: /^All/ }).boundingBox();
  await expect.poll(async () => Math.abs(await offset() - (chosen!.x - first!.x))).toBeLessThan(2);
});

test("on a phone the Tata bar shrinks while scrolling down and returns on the way up", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 500 });
  await fixture(page);
  await page.goto("/words");
  await expect(page.getByText("reservation", { exact: true })).toBeVisible();
  const bar = page.locator(".agent-launcher");
  const width = async () => (await bar.boundingBox())!.width;
  expect(await width()).toBeGreaterThan(300);
  await page.evaluate(() => window.scrollTo(0, 400));
  await expect.poll(width).toBeLessThan(60);
  await expect(page.getByRole("link", { name: "Talk with Tata" })).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 100));
  await expect.poll(width).toBeGreaterThan(300);
});

test("entrance motion is switched off when the device asks for reduced motion", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await fixture(page);
  await page.goto(`/words/lists/${GROUP}`);
  await expect(page.getByText("reservation", { exact: true })).toBeVisible();
  const longest = await page.locator(".dl-stagger > *").evaluateAll(items => Math.max(...items.flatMap(item => item.getAnimations().map(animation => Number(animation.effect!.getTiming().duration)))));
  expect(longest).toBeLessThan(1);
});
