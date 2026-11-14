import { expect, test } from "@playwright/test";
import { browserLaunchOptions } from "../../scripts/m1_runtime_helpers.mjs";

test.use({ launchOptions: browserLaunchOptions() });
const API = "/api/v1/v3";

// One review pass from the deck to the summary, in one language each: the server builds the exercises, the client
// sends only the learner's input, every answer carries the same pass id and its own event id.
const SCENARIOS = [
  {
    language: "en",
    cards: [
      { concept_id: "c-1", text: "leave", reading: null, is_new: false, due_at: "2026-11-01T00:00:00Z",
        exercise: { type: "choice", prompt: { text: "leave", reading: null, sentence: "I have to leave now.", options: ["rời đi", "cái bàn", "dòng sông"] } } },
      { concept_id: "c-2", text: "table", reading: null, is_new: true, due_at: null,
        exercise: { type: "cloze", prompt: { sentence: "The book is on the ____.", meaning: "cái bàn",
          source: { text: "The book is on the ____.", origin: "video", library_item_id: "lib-1", start_ms: 1200 } } } },
      { concept_id: "c-3", text: "river", reading: null, is_new: true, due_at: null,
        exercise: { type: "writing", prompt: { script: "letters", length: 5, meaning: "dòng sông" } } },
      { concept_id: "c-4", text: "garden", reading: null, is_new: true, due_at: null,
        exercise: { type: "flashcard", prompt: { text: "garden", reading: null, meaning: "khu vườn", sentence: null } } },
    ],
    steps: [
      { kind: "click", name: "rời đi", answer: { option: "rời đi" } },
      { kind: "type", text: "table", answer: { text: "table" } },
      { kind: "type", text: "river", answer: { text: "river", ignore_accents: false } },
      { kind: "rate", name: "Good", answer: { rating: "good" } },
    ],
  },
  {
    language: "zh",
    cards: [
      { concept_id: "z-1", text: "你好", reading: "nǐ hǎo", is_new: false, due_at: "2026-11-01T00:00:00Z",
        exercise: { type: "choice", prompt: { text: "你好", reading: "nǐ hǎo", sentence: null, options: ["xin chào", "cảm ơn", "tạm biệt"] } } },
      { concept_id: "z-2", text: "学习", reading: "xué xí", is_new: true, due_at: null,
        exercise: { type: "cloze", prompt: { sentence: "我喜欢____中文。", meaning: "học tập",
          source: { text: "我喜欢____中文。", origin: "example", library_item_id: null, start_ms: null } } } },
      { concept_id: "z-3", text: "中文", reading: "zhōng wén", is_new: true, due_at: null,
        exercise: { type: "writing", prompt: { script: "strokes", characters: "中文", reading: "zhōng wén", meaning: "tiếng Trung" } } },
    ],
    steps: [
      { kind: "click", name: "xin chào", answer: { option: "xin chào" } },
      { kind: "type", text: "学习", answer: { text: "学习" } },
      // The stroke data comes from a CDN this test blocks: the pad falls back to typing the characters.
      { kind: "type", text: "中文", answer: { text: "中文", mistakes: 0 } },
    ],
  },
] as const;

for (const scenario of SCENARIOS) {
  test(`a full review pass runs every card through one session screen: ${scenario.language}`, async ({ page }) => {
    const answers: Record<string, unknown>[] = [], unexpected: string[] = [], errors: string[] = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.addInitScript(() => localStorage.setItem("sb-ci-dummy-auth-token", JSON.stringify({
      access_token: "review.dummy.jwt", token_type: "bearer", refresh_token: "dummy-refresh", expires_in: 3600,
      expires_at: Math.floor(Date.now() / 1000) + 3600,
      user: { id: "review-ci-user", aud: "authenticated", role: "authenticated", email: "review@ci.invalid",
        app_metadata: {}, user_metadata: {}, created_at: "2026-01-01T00:00:00Z" },
    })));
    await page.route("**/*", route => {
      const request = route.request(), url = new URL(request.url()), path = url.pathname;
      if (path.startsWith(API + "/")) {
        expect(request.headers().authorization).toBe("Bearer review.dummy.jwt");
        let body: unknown;
        if (path.endsWith("/language-profile")) {
          body = { learning_language: scenario.language, support_language: "vi", is_complete: true };
        } else if (path.endsWith("/learner/me/lists")) {
          body = [];
        } else if (path === `${API}/learner/me/review/decks`) {
          body = { decks: [{ language_code: scenario.language, due_count: 1, new_count: scenario.cards.length - 1, total_count: scenario.cards.length }] };
        } else if (path === `${API}/learner/me/review/${scenario.language}/due`) {
          expect(url.searchParams.get("mode")).toBe("mixed");
          body = { language_code: scenario.language, due_count: 1, new_count: scenario.cards.length - 1, cards: scenario.cards };
        } else if (path === `${API}/learner/me/review/answers` && request.method() === "POST") {
          const sent = request.postDataJSON() as Record<string, unknown>;
          for (const field of ["correct", "grade", "score", "user_id", "expected"]) expect(sent).not.toHaveProperty(field);
          answers.push(sent);
          const card = scenario.cards.find(item => item.concept_id === sent.concept_id)!;
          body = { client_event_id: sent.client_event_id, concept_id: sent.concept_id, exercise_type: sent.exercise_type,
            outcome: "correct", correct: true, grade: "good", scheduled: true, next_review_at: "2026-11-20T00:00:00Z",
            expected: card.text, duplicate: false };
        } else {
          unexpected.push(`${request.method()} ${path}`);
          return route.abort();
        }
        return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
      }
      if (url.origin === "http://localhost:5173") return route.continue();
      return route.abort();
    });

    await page.goto("http://localhost:5173/review/quick");
    await expect(page).toHaveURL(new RegExp(`/review/${scenario.language}$`));
    for (const [index, step] of scenario.steps.entries()) {
      await expect(page.getByText(`Card ${index + 1} of ${scenario.cards.length}`)).toBeVisible();
      if (step.kind === "click") await page.getByRole("button", { name: step.name, exact: true }).click();
      if (step.kind === "type") {
        await page.getByRole("textbox", { name: "Your answer" }).fill(step.text);
        await page.getByRole("button", { name: "Check", exact: true }).click();
      }
      if (step.kind === "rate") {
        await page.getByRole("button", { name: "Show the answer" }).click();
        await page.getByRole("button", { name: step.name, exact: true }).click();
      }
      await expect(page.getByText("Correct", { exact: true })).toBeVisible();
      await page.getByRole("button", { name: "Next", exact: true }).click();
    }
    await expect(page.getByRole("heading", { name: "Review complete" })).toBeVisible();
    await expect(page.getByText(`${scenario.steps.length} of ${scenario.steps.length} right`)).toBeVisible();

    expect(answers.map(answer => answer.answer)).toEqual(scenario.steps.map(step => step.answer));
    expect(answers.map(answer => answer.concept_id)).toEqual(scenario.cards.slice(0, scenario.steps.length).map(card => card.concept_id));
    expect(new Set(answers.map(answer => answer.pass_id)).size).toBe(1);
    expect(new Set(answers.map(answer => answer.client_event_id)).size).toBe(answers.length);
    expect(answers.every(answer => answer.language_code === scenario.language)).toBe(true);
    expect(unexpected).toEqual([]);
    expect(errors).toEqual([]);
  });
}
