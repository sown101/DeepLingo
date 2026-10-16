import type { ApiClient } from "../../lib/api/apiClient";
import { ApiError } from "../../lib/api/errors";
import type {
  ActivityExecutionResult,
  VideoLearningSessionNext,
  VideoLearningSessionStart,
} from "../../lib/api/dto";
import { parseActivityResult, type ParsedActivity } from "../shared/activities/activityModels";
import { parseVideoSessionStart, parseVideoSessionNext } from "./learningSessionModels";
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

  async next(sessionId: string): Promise<{ state: VideoLearningSessionNext; activity: ParsedActivity | null }> {
    const raw = await this.client.get<unknown>(
      `/learner/me/video-learning-sessions/${sessionId}/next`,
      { timeoutMs: 45_000 },
    );
    const state = parseVideoSessionNext(raw);
    const activity =
      state.current_activity !== null ? parseActivityResult(state.current_activity) : null;
    return { state, activity };
  }
}

export type { ActivityExecutionResult };
