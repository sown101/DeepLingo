import { expect, test } from "@playwright/test";

for (const width of [390, 1440]) for (const theme of ["light", "dark"] as const) {
  test(`review controls use supplied components, ${width}px ${theme}`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    await page.addInitScript(() => localStorage.setItem("sb-ci-dummy-auth-token", JSON.stringify({
      access_token: "review-dummy.header.token", token_type: "bearer", refresh_token: "dummy-refresh", expires_in: 3600,
      expires_at: Math.floor(Date.now() / 1000) + 3600, user: { id: "review-ci-user", aud: "authenticated", role: "authenticated",
        email: "review@ci.invalid", app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" },
    })));
    const unexpected: string[] = [];
    await page.route("**/*", route => {
      const url = new URL(route.request().url());
      const json = (body: unknown) => route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
      if (url.pathname.startsWith("/api/")) {
        if (route.request().method() === "GET") {
          if (url.pathname.endsWith("/language-profile")) return json({ learning_language: "en", support_language: "vi", is_complete: true, declared_level: "A2" });
          if (url.pathname.endsWith("/lists")) return json([]);
          if (url.pathname.endsWith("/quick-review/skips")) return json({ concept_ids: [], words: [] });
          if (url.pathname.endsWith("/words")) return json({ words: [{ concept_id: "33333333-3333-4333-8333-000000000001",
            language_code: "en", text: "reservation", kind: "word", gloss: "A booking", list: "saved", saved: true,
            save_source: "manual", explicit: true, status: "active", added_at: "2026-10-31T00:00:00Z", next_review_at: null }], summary: null });
          if (url.pathname.endsWith("/examples")) return json({ examples: [] });
        }
        unexpected.push(`${route.request().method()} ${url.pathname}`); return route.abort();
      }
      if (url.origin === "http://localhost:5173") return route.continue();
      unexpected.push(url.origin); return route.abort();
    });
    await page.goto("/review/quick?mode=familiarize");
    await expect(page.getByRole("button", { name: "Flip card" })).toBeVisible();
    await page.evaluate(value => document.documentElement.dataset.theme = value, theme);
    const next = page.getByRole("button", { name: "Next card" });
    const previous = page.getByRole("button", { name: "Previous card" });
    await expect(previous).toBeDisabled();
    // Compare with the actual supplied component rather than copying its values into the test.
    const matches = await next.evaluate(element => {
      const probe = document.createElement("button"); probe.className = "dl-btn dl-btn--primary dl-btn--lg";
      document.body.append(probe);
      const actual = getComputedStyle(element), source = getComputedStyle(probe);
      const properties = ["borderRadius", "fontSize", "fontWeight", "lineHeight", "minHeight", "backgroundColor", "color"] as const;
      const result = properties.every(property => actual[property] === source[property]);
      probe.remove(); return result;
    });
    expect(matches).toBe(true);
    await next.hover();
    await expect(next).toHaveCSS("box-shadow", "none");
    const small = page.getByRole("button", { name: "Meaning first" });
    await expect(small).toHaveCSS("border-radius", "999px");
    const nav = await page.locator(".familiarization-navigation").boundingBox();
    const nextBox = await next.boundingBox();
    expect(Math.abs(nav!.x + nav!.width - nextBox!.x - nextBox!.width)).toBeLessThan(1);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: info.outputPath("review-controls.png"), fullPage: true });
    expect(unexpected).toEqual([]);
  });
}
