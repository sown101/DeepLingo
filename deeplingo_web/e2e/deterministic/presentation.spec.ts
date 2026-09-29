import { expect, test, type Page, type Route } from "@playwright/test";
import { ids, libraryDetail, reviewQueue, reviewSessions, practiceNext, practiceStart } from "../../src/contracts/backendV1Fixtures";

const API = "/api/v1/v3";
const JWT = "presentation-dummy-jwt.header.token";

function json(route: Route, body: unknown): Promise<void> {
  return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
}

async function setup(page: Page) {
  const session = {
    access_token: JWT,
    token_type: "bearer",
    expires_in: 3600,
    expires_at: Math.floor(Date.now() / 1000) + 3600,
    refresh_token: "presentation-dummy-refresh",
    user: {
      id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
      aud: "authenticated",
      role: "authenticated",
      email: "presentation@ci.invalid",
      app_metadata: {},
      user_metadata: {},
      created_at: "2026-01-01T00:00:00Z",
    },
  };
  await page.addInitScript(([key, value]) => window.localStorage.setItem(key, value as string), [
    "sb-ci-dummy-auth-token",
    JSON.stringify(session),
  ]);
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname.startsWith(`${API}/`)) {
      if (url.pathname === `${API}/learner/me/language-profile`) {
        return json(route, { learning_language: "en", support_language: "vi", is_complete: true });
      }
      if (url.pathname === `${API}/learner/me/library/videos/${ids.libraryItem}`) {
        return json(route, libraryDetail);
      }
      if (url.pathname.endsWith("/learning-sessions")) return json(route, practiceStart);
      if (url.pathname === `${API}/learner/me/video-learning-sessions/${ids.session}/next`) {
        return json(route, practiceNext.active);
      }
      if (url.pathname === `${API}/learner/me/review-queue`) return json(route, reviewQueue);
      if (url.pathname === `${API}/learner/me/review-sessions`) return json(route, reviewSessions.active);
      if (url.pathname === `${API}/learner/me/review-sessions/${ids.session}/next`) {
        return json(route, reviewSessions.active);
      }
      return route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ detail: "fixture route not found" }) });
    }
    if (url.origin === "http://localhost:5173") return route.continue();
    return route.abort();
  });
}

for (const width of [320, 390, 768, 1440]) {
  test(`Practice and Review remain readable without horizontal overflow at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await setup(page);

    await page.goto(`/library/videos/${ids.libraryItem}/practice`);
    await expect(page.getByRole("heading", { name: "Practice", level: 1 })).toBeVisible();
    await expect(page.getByText("Practice progress")).toBeVisible();
    await expect(page.locator(".session-progress-count")).toHaveText("0 of 2");
    await expect(page.getByLabel("Your answer for the blank")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);

    await page.goto("/review");
    await expect(page.getByRole("heading", { name: "Review", level: 1 })).toBeVisible();
    await userEventClick(page, "Start review");
    await expect(page.getByText("Choose one")).toBeVisible();
    await expect(page.getByRole("radio").first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
  });
}

async function userEventClick(page: Page, name: string) {
  await page.getByRole("button", { name, exact: true }).click();
}
