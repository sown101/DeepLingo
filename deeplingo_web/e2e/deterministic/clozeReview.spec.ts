import { expect, test } from "@playwright/test";
import { browserLaunchOptions } from "../../scripts/m1_runtime_helpers.mjs";

test.use({ launchOptions: browserLaunchOptions() });
const SESSION = "77777777-8888-4999-8aaa-bbbbbbbbbbbb";
const ACTIVITY = "88888888-9999-4aaa-8bbb-cccccccccccc";
const GROUP = "55555555-5555-4555-8555-555555555555";
const API = "/api/v1/v3";

for (const scenario of [
  { language: "en", text: "Gợi ý: Trì hoãn\n\nWe ______ the trip.", typed: " put   IT off " },
  { language: "zh", text: "Gợi ý: Học tập\n\n我喜欢______中文。", typed: "学习" },
]) {
  test(`cloze review submits only text and finishes its batch: ${scenario.language}`, async ({ page }) => {
    let answered = false;
    const submissions: unknown[] = [], unexpected: string[] = [], errors: string[] = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.addInitScript(() => localStorage.setItem("sb-ci-dummy-auth-token", JSON.stringify({
      access_token: "cloze.dummy.jwt", token_type: "bearer", refresh_token: "dummy-refresh", expires_in: 3600,
      expires_at: Math.floor(Date.now() / 1000) + 3600,
      user: { id: "cloze-ci-user", aud: "authenticated", role: "authenticated", email: "cloze@ci.invalid",
        app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" },
    })));
    await page.route("**/*", route => {
      const request = route.request(), url = new URL(request.url()), path = url.pathname;
      if (path.startsWith(API + "/")) {
        expect(request.headers().authorization).toBe("Bearer cloze.dummy.jwt");
        let body: unknown, status = 200;
        if (path.endsWith("/language-profile")) {
          body = { learning_language: scenario.language, support_language: "vi", is_complete: true };
        } else if (path.endsWith("/learner/me/lists")) {
          body = [];
        } else if (path === `${API}/learner/me/quick-review/sessions` && request.method() === "POST") {
          expect(url.searchParams.get("question_type")).toBe("cloze");
          expect(url.searchParams.get("group_id")).toBe(GROUP);
          expect(request.postDataJSON()).toEqual({});
          status = answered ? 409 : 200;
          body = answered ? { detail: { code: "quick_review_empty" } } : {
            session_id: SESSION, session_type: "practice", status: "active", created: true,
            activity_count: 1, next_session_activity_id: ACTIVITY,
          };
        } else if (path === `${API}/learner/me/quick-review/sessions/${SESSION}/next`) {
          body = { session_id: SESSION, status: answered ? "completed" : "active", activity_count: 1,
            completed_count: answered ? 1 : 0, current_activity: answered ? null : {
              status: "ready", metadata: {}, activity: { session_activity_id: ACTIVITY,
                activity_type: "cloze", learning_object_id: null, language_code: scenario.language,
                execution: { cloze_text: scenario.text } },
            } };
        } else if (path === `${API}/learner/me/session-activities/${ACTIVITY}/answer` && request.method() === "POST") {
          const submitted = request.postDataJSON();
          expect(submitted.raw_response).toEqual({ text: scenario.typed.trim() });
          expect(submitted).not.toHaveProperty("score");
          expect(submitted).not.toHaveProperty("expected_response");
          submissions.push(submitted.raw_response);
          answered = true;
          body = { outcome: "correct", correct: true, score: 1, feedback_text: "Đúng rồi." };
        } else {
          unexpected.push(`${request.method()} ${path}`);
          return route.abort();
        }
        return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
      }
      if (url.origin === "http://localhost:5173") return route.continue();
      return route.abort();
    });
    await page.goto(`http://localhost:5173/review/quick?question_type=cloze&group_id=${GROUP}`);
    await expect(page.getByRole("tab", { name: "Fill in the blank" })).toHaveAttribute("aria-selected", "true");
    if (scenario.language === "zh") {
      await expect(page.getByText("Chinese: type Chinese characters, not pinyin.")).toBeVisible();
    }
    await page.getByRole("textbox", { name: "Your answer for the blank" }).fill(scenario.typed);
    await page.getByRole("button", { name: "Check", exact: true }).click();
    await expect(page.getByText("Đúng rồi.")).toBeVisible();
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Quick review done" })).toBeVisible();
    expect(submissions).toEqual([{ text: scenario.typed.trim() }]);
    expect(unexpected).toEqual([]);
    expect(errors).toEqual([]);
  });
}
