import { expect, test, type Page } from "@playwright/test";

const API = "/api/v1/v3/learner/me";
const GROUP = "55555555-5555-4555-8555-555555555555";
const texts = ["reservation", "itinerary", "check in", "boarding pass", "layover", "sightseeing", "souvenir", "luggage", "round trip", "accommodation", "landing", "departure"];
const words = texts.map((text, index) => ({
  concept_id: `${index + 10}666666-6666-4666-8666-666666666666`, language_code: "en", text, gloss: `meaning ${index}`, kind: "word",
  list: "saved", saved: true, save_source: "manual", explicit: true, status: "active", rung: index % 2 ? 3 : 0,
  next_review_at: index < 4 ? "2026-01-01T00:00:00Z" : null,
}));
words[0].gloss = "đặt chỗ";
const WORK = "77777777-7777-4777-8777-777777777777";
const shelf = [
  { id: GROUP, language_code: "en", name: "Travel", description: null, word_count: words.length, waiting_count: 0 },
  { id: WORK, language_code: "en", name: "Work", description: null, word_count: 3, waiting_count: 0 },
  { id: "hsk-3", language_code: "zh", name: "HSK 3", description: null, word_count: 8, waiting_count: 0 },
];

async function fixture(page: Page) {
  const writes: string[] = [];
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
      const method = route.request().method();
      if (method !== "GET") writes.push(`${method} ${path.replace(API, "")}`);
      if (path === `${API}/lists`) return json(shelf);
      if (path === `${API}/dictionary/search`) return json([{ entry_id: "e1", headword: "harbour", level: null, senses: [{ sense_id: "s1", text: "a place for ships", part_of_speech: "noun", reading: null, example: null, meaning: "bến cảng" }] }]);
      if (method === "POST" && path === `${API}/words`) return json({ ...words[0], concept_id: "99999999-9999-4999-8999-999999999999", text: "harbour" });
      if ((method === "PUT" || method === "DELETE") && path.includes("/words/")) return route.fulfill({ status: 204 });
      if (path === `${API}/language-profile`) return json({ learning_language: "en", support_language: "vi", declared_level: "B1", is_complete: true });
      if (path === `${API}/lists/${GROUP}`) return json({ id: GROUP, language_code: "en", name: "Travel", description: null, word_count: words.length, waiting_count: 0, words, waiting: [] });
      if (path === `${API}/words`) return json({ words, summary: null });
      if (path === `${API}/quick-review/skips`) return json({ concept_ids: [], words: [] });
      if (path.endsWith("/examples")) return json({ examples: [] });
      return route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
    }
    return url.origin === "http://localhost:5173" ? route.continue() : route.abort();
  });
  return writes;
}

for (const width of [390, 1440]) {
  test(`the shelf leads with today's review and groups notebooks by language, ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 });
    await fixture(page);
    await page.goto("/words/lists");
    await expect(page.getByText("4 words to review today")).toBeVisible();
    await expect(page.getByRole("link", { name: "Review now" })).toHaveAttribute("href", "/review/quick");
    await expect(page.getByRole("heading", { name: "English", level: 2 })).toBeVisible();
    await expect(page.getByRole("heading", { name: "中文", level: 2 })).toBeVisible();
    await expect(page.locator(".shelf-group").first().locator(".notebook-tile")).toHaveCount(2);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: info.outputPath(`shelf-${width}.png`), fullPage: true, animations: "disabled" });
  });
}

test("a notebook can be searched without tone marks, sorted and used for self-testing", async ({ page }, info) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await fixture(page);
  await page.goto(`/words/lists/${GROUP}`);
  const rows = page.locator(".word-row");
  await expect(rows).toHaveCount(texts.length);
  await page.getByRole("searchbox", { name: "Search words" }).fill("dat cho");
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText("reservation");
  await page.getByRole("searchbox", { name: "Search words" }).fill("");
  await page.getByRole("button", { name: "Display options" }).click();
  await page.getByRole("button", { name: "A–Z" }).click();
  await expect(rows.first()).toContainText("accommodation");
  await page.getByRole("button", { name: "Oldest" }).click();
  await expect(rows.first()).toContainText("departure");
  await page.getByRole("button", { name: "Hide meanings" }).click();
  const gloss = rows.first().locator(".word-row__gloss");
  await expect.poll(() => gloss.evaluate(element => getComputedStyle(element).color)).toBe("rgba(0, 0, 0, 0)");
  await page.screenshot({ path: info.outputPath("tools-open.png"), fullPage: true, animations: "disabled" });
  await page.getByRole("button", { name: "Examples for departure" }).click();
  await expect.poll(() => gloss.evaluate(element => getComputedStyle(element).color)).not.toBe("rgba(0, 0, 0, 0)");
});

test("selected words can be removed together, keeping them saved", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const writes = await fixture(page);
  page.on("dialog", dialog => void dialog.accept());
  await page.goto(`/words/lists/${GROUP}`);
  await page.getByRole("button", { name: "Select words" }).click();
  await page.getByRole("button", { name: "Select reservation" }).click();
  await page.getByRole("button", { name: "Select itinerary" }).click();
  await expect(page.getByText("2 selected")).toBeVisible();
  await page.getByRole("region", { name: "Select words" }).getByRole("button", { name: "Remove from notebook" }).click();
  await expect(page.getByRole("region", { name: "Select words" })).toHaveCount(0);
  expect(writes).toHaveLength(2);
  expect(writes.every(write => write.startsWith(`DELETE /lists/${GROUP}/words/`))).toBe(true);
});

test("selected words move to another notebook of the same language", async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const writes = await fixture(page);
  await page.goto(`/words/lists/${GROUP}`);
  await page.getByRole("button", { name: "Select words" }).click();
  await page.getByRole("button", { name: "Select reservation" }).click();
  const bar = page.getByRole("region", { name: "Select words" });
  await bar.getByRole("button", { name: "Move to notebook" }).click();
  await expect(bar.getByRole("button", { name: "HSK 3" })).toHaveCount(0);
  await page.screenshot({ path: info.outputPath("move.png"), animations: "disabled" });
  await bar.getByRole("button", { name: "Work" }).click();
  await expect(bar).toHaveCount(0);
  expect(writes).toEqual([`PUT /lists/${WORK}/words/${words[0].concept_id}`, `DELETE /lists/${GROUP}/words/${words[0].concept_id}`]);
});

test("a word found in the dictionary is saved and put in this notebook", async ({ page }, info) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const writes = await fixture(page);
  await page.goto(`/words/lists/${GROUP}`);
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await page.getByRole("tab", { name: "Look up a word" }).click();
  await page.getByLabel("Add a word").fill("harbour");
  await page.getByLabel("Add a word").press("Enter");
  await page.locator(".add-word").getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByText("“harbour” was added to this notebook.")).toBeVisible();
  expect(writes.filter(write => !write.endsWith("/examples"))).toEqual(["POST /words", `PUT /lists/${GROUP}/words/99999999-9999-4999-8999-999999999999`]);
  await page.screenshot({ path: info.outputPath("add-lookup.png"), fullPage: true, animations: "disabled" });
});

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
