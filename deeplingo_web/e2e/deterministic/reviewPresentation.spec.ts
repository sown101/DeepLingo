import { expect, test } from "@playwright/test";

for (const width of [390, 1440]) {
  test(`clean word screens and real card motion, ${width}px`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    await page.emulateMedia({ reducedMotion: "no-preference" });
    const writes: string[] = [], unexpected: string[] = [];
    await page.addInitScript(() => localStorage.setItem("sb-ci-dummy-auth-token", JSON.stringify({
      access_token: "review-dummy.header.token", token_type: "bearer", refresh_token: "dummy-refresh", expires_in: 3600,
      expires_at: Math.floor(Date.now() / 1000) + 3600, user: { id: "review-ci-user", aud: "authenticated", role: "authenticated",
        email: "review@ci.invalid", app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" },
    })));
    await page.route("**/*", route => {
      const url = new URL(route.request().url());
      const json = (body: unknown) => route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
      if (url.pathname.startsWith("/api/")) {
        if (route.request().method() !== "GET") { writes.push(url.pathname); return route.abort(); }
        if (url.pathname.endsWith("/language-profile")) return json({ learning_language: "en", support_language: "vi", is_complete: true, declared_level: "A2" });
        if (url.pathname.endsWith("/lists")) return json([]);
        if (url.pathname.endsWith("/quick-review/skips")) return json({ concept_ids: [], words: [] });
        if (url.pathname.endsWith("/words")) return json({ words: ["reservation", "itinerary"].map((text, index) => ({
          concept_id: `33333333-3333-4333-8333-${String(index + 1).padStart(12, "0")}`, language_code: "en", text,
          kind: "word", gloss: index ? "A plan for a journey." : "An arrangement to keep a place.", list: "saved", saved: true,
          save_source: "manual", explicit: true, status: "active", added_at: `2026-10-${31 - index}T00:00:00Z`, next_review_at: null,
        })), summary: null });
        if (url.pathname.endsWith("/examples")) {
          expect(url.searchParams.get("read_only")).toBe("true"); return json({ examples: [] });
        }
        unexpected.push(url.pathname); return route.abort();
      }
      if (url.origin === "http://localhost:5173") return route.continue();
      unexpected.push(url.origin); return route.abort();
    });
    await page.goto("/words");
    await expect(page.getByText("reservation", { exact: true })).toBeVisible();
    const main = page.getByRole("main");
    for (const name of ["Speak with your agent", "Notebooks", "Learning progress"]) {
      await expect(main.getByRole("link", { name, exact: true })).toHaveCount(0);
    }
    await expect(page.getByText("Saved words are ready for review right away.", { exact: false })).toHaveCount(0);
    await page.goto("/review/quick?mode=familiarize");
    await expect(page.getByRole("link", { name: "Leave practice" })).toHaveCount(0);
    const card = page.getByRole("button", { name: "Flip card" });
    const inner = page.locator(".review-flip-inner");
    await expect(card.locator('[aria-hidden="false"]')).toContainText("reservation");
    await inner.evaluate(element => element.addEventListener("transitionrun", () => {
      for (const animation of element.getAnimations()) { animation.pause(); animation.currentTime = 100; }
    }, { once: true }));
    await card.click();
    await expect(card).toHaveAttribute("aria-pressed", "true");
    await expect.poll(() => inner.evaluate(element => element.getAnimations().some(animation => animation.playState === "paused"))).toBe(true);
    expect(await inner.evaluate(element => element.getAnimations()[0].effect!.getTiming().duration)).toBe(420);
    expect(await inner.evaluate(element => getComputedStyle(element).transform)).toContain("matrix3d");
    await page.screenshot({ path: info.outputPath("flip-in-motion.png") });
    await inner.evaluate(element => element.getAnimations().forEach(animation => animation.finish()));
    await expect(card.locator('[aria-hidden="false"]')).toContainText("An arrangement to keep a place.");
    expect(await page.getByRole("button", { name: "Next card" }).evaluate(element => {
      const r = element.getBoundingClientRect();
      return element.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
    })).toBe(true);
    await page.getByRole("button", { name: "Next card" }).click();
    await expect(card.locator('[aria-hidden="false"]')).toContainText("itinerary");
    await expect(card).toHaveAttribute("aria-pressed", "false");
    await page.emulateMedia({ reducedMotion: "reduce" });
    await card.click();
    await expect(card.locator('[aria-hidden="false"]')).toContainText("A plan for a journey.");
    expect(await inner.evaluate(element => element.getAnimations().length)).toBe(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    expect(writes).toEqual([]); expect(unexpected).toEqual([]);
    await page.screenshot({ path: info.outputPath("meaning-face.png") });
    const session = "11111111-2222-3333-4444-555555555555", activity = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
    let graded = false, answers = 0;
    await page.route("**/learner/me/quick-review/sessions", route => {
      return graded ? route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ detail: { code: "quick_review_empty" } }) })
        : route.fulfill({ contentType: "application/json", body: JSON.stringify({ session_id: session, session_type: "practice", status: "active",
          created: true, activity_count: 1, next_session_activity_id: activity }) });
    });
    await page.route(`**/learner/me/quick-review/sessions/${session}/next`, route => route.fulfill({ contentType: "application/json", body: JSON.stringify({
      session_id: session, status: graded ? "completed" : "active", activity_count: 1, completed_count: graded ? 1 : 0,
      current_activity: graded ? null : { status: "ready", reason: null, metadata: {}, activity: {
        session_activity_id: activity, activity_type: "mcq", learning_object_id: null, language_code: "en",
        execution: { question: "What does reservation mean?", options: ["A booking", "A journey", "A ticket", "I do not know"] },
      } },
    }) }));
    await page.route(`**/learner/me/session-activities/${activity}/answer`, route => {
      const body = route.request().postDataJSON();
      expect(Object.keys(body).sort()).toEqual(["raw_response", "submission_id"]);
      expect(body.raw_response).toEqual({ selected_option: 1 });
      answers++; graded = true;
      return route.fulfill({ contentType: "application/json", body: JSON.stringify({ outcome: "incorrect", correct: false, score: 0, feedback_text: "Try this word again." }) });
    });
    await page.getByRole("tab", { name: "Choose an answer", exact: true }).click();
    const question = page.getByRole("heading", { name: "What does reservation mean?" });
    await expect(question).toBeVisible();
    await page.getByRole("radio", { name: "A journey", exact: true }).click();
    await page.getByRole("button", { name: "Check", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Not quite.", exact: true })).toBeVisible();
    await expect(question).toBeVisible();
    const selected = page.locator('[role="radio"][data-result="incorrect"]');
    await expect(selected).toContainText("A journey");
    await expect(selected).toBeDisabled();
    await expect(page.locator('[role="radio"][data-result="correct"]')).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Check", exact: true })).toHaveCount(0);
    expect(answers).toBe(1);
    const continueButton = page.getByRole("button", { name: "Continue", exact: true });
    const primaryColor = await continueButton.evaluate(element => {
      const probe = document.createElement("span"); probe.style.color = "var(--blue-strong)"; element.append(probe);
      const color = getComputedStyle(probe).color; probe.remove(); return color;
    });
    await expect(continueButton).toHaveCSS("background-color", primaryColor);
    const explanation = await page.getByText("Try this word again.", { exact: true }).boundingBox();
    const continueBox = await continueButton.boundingBox();
    expect(explanation!.y + explanation!.height).toBeLessThanOrEqual(continueBox!.y);
    const dock = await page.locator(".agent-launcher").boundingBox();
    expect(continueBox!.y + continueBox!.height).toBeLessThanOrEqual(dock!.y);
    await page.screenshot({ path: info.outputPath("graded-in-place.png") });
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Quick review done" })).toBeVisible();
    await expect(main.getByRole("link", { name: "Home", exact: true })).toHaveCount(0);
    expect(writes).toEqual([]); expect(unexpected).toEqual([]);
  });
}
