import { expect, test } from "@playwright/test";

for (const language of ["en", "zh"]) {
  test(`grammar review ${language}: private results through explicit stored-answer requests`, async ({ page }) => {
    if (language === "zh") await page.setViewportSize({ width: 390, height: 844 });
    const errors: string[] = []; page.on("pageerror", error => errors.push(error.message));
    const writes: Record<string, unknown>[] = [];
    const level = language === "en" ? "A1" : "HSK1";
    const question = { id: `${language}.test.1`, grammar_key: `${language}.test`,
      prompt: language === "en" ? "Synthetic English question" : "测试题",
      options: ["a", "b", "c", "d"].map(id => ({ id, text: `Option ${id}` })) };
    const session = { access_token: "grammar-dummy-jwt.header.token", token_type: "bearer", expires_in: 3600,
      expires_at: Math.floor(Date.now() / 1000) + 3600, refresh_token: "grammar-dummy-refresh",
      user: { id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", aud: "authenticated", role: "authenticated",
        email: "grammar@ci.invalid", app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" } };
    await page.addInitScript(value => { if (location.origin === "http://localhost:5173")
      localStorage.setItem("sb-ci-dummy-auth-token", value); }, JSON.stringify(session));
    await page.route("**/*", async route => {
      const url = new URL(route.request().url());
      const json = (body: unknown) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
      if (url.pathname.startsWith("/api/v1/v3/")) {
        const path = url.pathname.replace("/api/v1/v3", "");
        if (path === "/learner/me/language-profile") return json({ learning_language: language, support_language: "vi", is_complete: true });
        if (path === "/learner/me/lists") return json([]);
        if (path === "/learner/me/words") return json({ words: [], summary: null });
        if (path === "/learner/me/grammar-review") return json({ language, support_language: "vi", levels: [level],
          bank_hash: "a".repeat(64), topics: [{ key: "test", title: "Test topic" }],
          points: [{ key: question.grammar_key, title: "Test point", topic_key: "test", correct_count: writes.length, incorrect_count: 0 }],
          questions: url.searchParams.has("level") ? [question] : [] });
        if (route.request().method() !== "GET") {
          writes.push(route.request().postDataJSON());
          expect(path).toBe("/learner/me/grammar-review/answers");
          const body = writes[writes.length - 1];
          expect(Object.keys(body).sort()).toEqual(["attempt_id", "bank_hash", "question_id", "selected_option_id"]);
          return json({ attempt_id: body.attempt_id, question_id: body.question_id, is_correct: true,
            correct_option_id: "a", explanation: "Stored grammar explanation" });
        }
        return route.fulfill({ status: 404, body: "{}", contentType: "application/json" });
      }
      return url.origin === "http://localhost:5173" ? route.continue() : route.abort();
    });
    await page.goto("/review/quick?mode=familiarize");
    await page.getByRole("tab", { name: "Grammar", exact: true }).click();
    await expect(page.getByRole("tab", { name: "Grammar", exact: true })).toHaveAttribute("aria-selected", "true");
    expect(writes).toHaveLength(0);
    await page.getByRole("button", { name: "Start" }).click();
    await page.getByLabel("Option a").check();
    await page.getByRole("button", { name: "Check" }).click();
    await expect(page.getByText("Stored grammar explanation")).toBeVisible();
    await page.getByRole("button", { name: "Next question" }).click();
    await expect(page.getByText("Practice round complete.")).toBeVisible();
    expect(writes).toHaveLength(1); expect(errors).toEqual([]);
  });
}
