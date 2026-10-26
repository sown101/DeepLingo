import type { ApiClient } from "../../lib/api/apiClient";
import { ApiError } from "../../lib/api/errors";
import type { ReviewQueuePreview, ReviewSessionState } from "../../lib/api/dto";
import { parseReviewForecast, parseReviewQueuePreview, parseReviewSessionState, type ReviewForecast } from "./reviewModels";
import { ActivityAttemptApi } from "../shared/activities/activityAttemptApi";

export class ReviewApi {
  readonly attempts: ActivityAttemptApi;

  constructor(private readonly client: ApiClient) {
    this.attempts = new ActivityAttemptApi(client);
    this.attempts.setContext("review");
  }

  async loadForecast(days = 7): Promise<ReviewForecast> {
    return parseReviewForecast(
      await this.client.get<unknown>("/learner/me/review-forecast", {
        query: { days: String(days), utc_offset_minutes: String(-new Date().getTimezoneOffset()) },
      }),
    );
  }

  async previewQueue(maxItems = 1): Promise<ReviewQueuePreview> {
    return parseReviewQueuePreview(
      await this.client.get<unknown>("/learner/me/review-queue", {
        query: { max_items: String(maxItems) },
      }),
    );
  }

  async startOrResume(maxItems = 10): Promise<ReviewSessionState> {
    // Review materialization can exceed short mobile-style timeouts; give the
    // server-owned path a generous budget instead of failing early.
    const raw = await this.client.post<unknown>(
      "/learner/me/review-sessions",
      { max_items: maxItems },
      { timeoutMs: 45_000 },
    );
    const result = parseReviewSessionState(raw);
    this.attempts.setContext("review", result.session?.id ?? "");
    return result;
  }

  async getSessionState(sessionId: string): Promise<ReviewSessionState> {
    return parseReviewSessionState(
      await this.client.get<unknown>(`/learner/me/review-sessions/${sessionId}`, {
        timeoutMs: 45_000,
      }),
    );
  }

  async nextActivity(sessionId: string): Promise<ReviewSessionState> {
    return parseReviewSessionState(
      await this.client.get<unknown>(`/learner/me/review-sessions/${sessionId}/next`, {
        timeoutMs: 45_000,
      }),
    );
  }
}

export { ApiError };
