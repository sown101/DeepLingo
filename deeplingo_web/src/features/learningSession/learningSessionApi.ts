import type { ApiClient } from "../../lib/api/apiClient";
import { ApiError } from "../../lib/api/errors";
import type {
  ActivityExecutionResult,
  VideoLearningSessionNext,
  VideoLearningSessionStart,
} from "../../lib/api/dto";
import { parseActivityResult, type ParsedActivity } from "../shared/activities/activityModels";
import {
  parseQuickReviewPreview,
  parseVideoSessionStart,
  parseVideoSessionNext,
  QUICK_REVIEW_MAX_ACTIVITIES,
  type QuickReviewPreview,
} from "./learningSessionModels";
import { ActivityAttemptApi } from "../shared/activities/activityAttemptApi";

export class LearningSessionApi {
  readonly attempts: ActivityAttemptApi;

  constructor(private readonly client: ApiClient) {
    this.attempts = new ActivityAttemptApi(client);
  }

  async startOrResume(libraryItemId: string): Promise<VideoLearningSessionStart> {
    this.attempts.setContext("practice:" + libraryItemId);
    try {
      const raw = await this.client.post<unknown>(
        `/learner/me/library/videos/${libraryItemId}/learning-sessions`,
        {},
      );
      const result = parseVideoSessionStart(raw);
      this.attempts.setContext("practice:" + libraryItemId, result.session_id);
      return result;
    } catch (error) {
      if (error instanceof ApiError && error.detail.code === "practice_temporarily_unavailable") {
        throw error;
      }
      throw error;
    }
  }

  // ADR-020 "I know this": a short check on one occurrence, run like video practice.
  async startKnownCheck(libraryItemId: string, learningObjectId: string): Promise<VideoLearningSessionStart> {
    this.attempts.setContext("known:" + learningObjectId);
    const raw = await this.client.post<unknown>(
      `/learner/me/library/videos/${libraryItemId}/known-checks`,
      { learning_object_id: learningObjectId },
    );
    const result = parseVideoSessionStart(raw);
    this.attempts.setContext("known:" + learningObjectId, result.session_id);
    return result;
  }

  // ADR-020 section 7: one "choose the meaning" question on a saved word's example sentence.
  // The learner sends no content; the server picks the example and the options.
  // M1 S5: resume the open Quick review batch, or let the server build one.
  async startQuickReview(): Promise<VideoLearningSessionStart> {
    this.attempts.setContext("quick-review");
    const raw = await this.client.post<unknown>("/learner/me/quick-review/sessions", {});
    const result = parseVideoSessionStart(raw, QUICK_REVIEW_MAX_ACTIVITIES);
    this.attempts.setContext("quick-review", result.session_id);
    return result;
  }

  // M1 S7d: "Bỏ mục này". Only selectors; the server records the skip and closes the question.
  async skipQuickReviewItem(sessionId: string, activityId: string): Promise<{ conceptId: string; questionClosed: boolean }> {
    const raw = await this.client.post<unknown>(
      `/learner/me/quick-review/sessions/${sessionId}/activities/${activityId}/skip`, {},
    );
    const r = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : null;
    if (!r || typeof r.concept_id !== "string" || typeof r.question_closed !== "boolean") {
      throw new ApiError("parse", null, { message: "Invalid skip response" });
    }
    return { conceptId: r.concept_id, questionClosed: r.question_closed };
  }

  // The skipped words, including ones only looked up (never saved), so each can be added back.
  async listQuickReviewSkips(): Promise<{ conceptIds: string[]; words: { conceptId: string; text: string }[] }> {
    const raw = await this.client.get<unknown>("/learner/me/quick-review/skips");
    const r = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : null;
    const words = r && Array.isArray(r.words) ? r.words : [];
    if (!r || !Array.isArray(r.concept_ids) || !r.concept_ids.every((id) => typeof id === "string")
        || !words.every((w) => w && typeof w === "object" && typeof (w as Record<string, unknown>).concept_id === "string"
                               && typeof (w as Record<string, unknown>).text === "string")) {
      throw new ApiError("parse", null, { message: "Invalid skips response" });
    }
    return {
      conceptIds: r.concept_ids as string[],
      words: (words as Record<string, string>[]).map((w) => ({ conceptId: w.concept_id, text: w.text })),
    };
  }

  async restoreQuickReviewWord(conceptId: string): Promise<void> {
    await this.client.request<unknown>("DELETE", `/learner/me/quick-review/skips/${encodeURIComponent(conceptId)}`);
  }

  async previewQuickReview(): Promise<QuickReviewPreview> {
    return parseQuickReviewPreview(await this.client.get<unknown>("/learner/me/quick-review"));
  }

  async startExamplePractice(conceptId: string): Promise<VideoLearningSessionStart> {
    this.attempts.setContext("example:" + conceptId);
    const raw = await this.client.post<unknown>(
      `/learner/me/words/${encodeURIComponent(conceptId)}/practice`,
      {},
    );
    const result = parseVideoSessionStart(raw);
    this.attempts.setContext("example:" + conceptId, result.session_id);
    return result;
  }

  // Practice, known checks and example practice: this next may generate the activity on the server.
  async next(sessionId: string): Promise<{ state: VideoLearningSessionNext; activity: ParsedActivity | null }> {
    return decodeNext(await this.client.get<unknown>(
      `/learner/me/video-learning-sessions/${sessionId}/next`,
      { timeoutMs: 45_000 },
    ));
  }

  // M1 Quick review: the next stored question of the batch; the server generates nothing here.
  async nextQuickReview(sessionId: string): Promise<{ state: VideoLearningSessionNext; activity: ParsedActivity | null }> {
    return decodeNext(await this.client.get<unknown>(`/learner/me/quick-review/sessions/${sessionId}/next`),
      QUICK_REVIEW_MAX_ACTIVITIES);
  }
}

export type { ActivityExecutionResult };

function decodeNext(raw: unknown, maxActivities?: number): { state: VideoLearningSessionNext; activity: ParsedActivity | null } {
  const state = parseVideoSessionNext(raw, maxActivities);
  return { state, activity: state.current_activity !== null ? parseActivityResult(state.current_activity) : null };
}
