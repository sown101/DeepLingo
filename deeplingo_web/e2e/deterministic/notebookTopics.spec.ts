import { expect, test } from "@playwright/test";

for (const language of ["en", "zh"]) test(`notebook topics ${language}: proposal is read-only until one explicit confirmation`, async ({ page }) => {
  if (language === "zh") await page.setViewportSize({ width: 390, height: 844 });
  const id = "11111111-2222-4333-8444-555555555555";
  const group = { name: "Food", concept_ids: [id] };
  let proposals = 0, confirmations = 0;
  const errors: string[] = []; page.on("pageerror", error => errors.push(error.message));
  const session = { access_token: "topic-dummy-jwt.header.token", token_type: "bearer", expires_in: 3600,
    expires_at: Math.floor(Date.now() / 1000) + 3600, refresh_token: "topic-dummy-refresh",
    user: { id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", aud: "authenticated", role: "authenticated",
      email: "topics@ci.invalid", app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" } };
  await page.addInitScript(value => { if (location.origin === "http://localhost:5173")
    localStorage.setItem("sb-ci-dummy-auth-token", value); }, JSON.stringify(session));
  await page.route("**/*", async route => {
    const url = new URL(route.request().url());
    const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (url.pathname.startsWith("/api/v1/v3/")) {
      const path = url.pathname.replace("/api/v1/v3", "");
      if (path === "/learner/me/language-profile") return json({ learning_language: language, support_language: "vi", is_complete: true });
      if (path === "/learner/me/agent/consent") return json({ status: "granted", decided_at: "2026-10-31T01:00:00Z" });
      if (path === "/learner/me/lists") return json([]);
      if (path === "/learner/me/words") return json({ words: [{ concept_id: id, language_code: language,
        text: language === "en" ? "apple" : "苹果", kind: "vocabulary", gloss: null, list: "saved", saved: true,
        status: "active", rung: 0, priority: 100, explicit: true }], summary: null });
      if (path === "/learner/me/lists/topic-proposals") {
        proposals++; expect(route.request().postDataJSON()).toEqual({ concept_ids: [id] }); return json({ groups: [group] });
      }
      if (path === "/learner/me/lists/apply-topic-proposal") {
        confirmations++; expect(route.request().postDataJSON()).toEqual(group);
        return json({ group_id: "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", added_count: 1 });
      }
      expect(route.request().method()).toBe("GET");
      return route.fulfill({ status: 404, contentType: "application/json", body: "{}" });
    }
    return url.origin === "http://localhost:5173" ? route.continue() : route.abort();
  });
  await page.goto("/words/lists");
  await expect(page.getByRole("button", { name: "Agent suggests word groups" })).toHaveCount(0);
  await page.getByRole("button", { name: "Open agent", exact: true }).click();
  await page.getByRole("button", { name: "Organise saved words", exact: true }).click();
  const word = page.getByRole("checkbox", { name: language === "en" ? "apple" : "苹果" });
  await expect(word).toBeVisible(); expect(proposals).toBe(0); expect(confirmations).toBe(0);
  await word.check(); await page.getByRole("button", { name: "Propose groups" }).click();
  await expect(page.getByRole("button", { name: "Confirm group Food" })).toBeVisible(); expect(confirmations).toBe(0);
  await page.getByRole("button", { name: "Discard proposal / choose again" }).click(); expect(confirmations).toBe(0);
  await page.getByRole("button", { name: "Propose groups" }).click();
  await page.getByRole("button", { name: "Confirm group Food" }).click();
  await expect(page.getByRole("link", { name: "Open notebook Food" })).toBeVisible();
  expect(proposals).toBe(2); expect(confirmations).toBe(1); expect(errors).toEqual([]);
});
