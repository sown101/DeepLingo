import type { ApiClient } from "../../../lib/api/apiClient";
import type { ActivityAnswer, AssessmentFeedback, AttemptReceipt } from "./activityModels";
import { parseAssessmentFeedback, parseAttemptReceipt } from "./activityModels";

export class ActivityAttemptApi {
  constructor(private readonly client: ApiClient) {}

  async submitAttempt(sessionActivityId: string, answer: ActivityAnswer): Promise<AttemptReceipt> {
    const raw = await this.client.post<unknown>(
      `/learner/me/session-activities/${sessionActivityId}/attempts`,
      { raw_response: answer },
    );
    return parseAttemptReceipt(raw);
  }

  async assessAttempt(attemptId: string): Promise<AssessmentFeedback> {
    const raw = await this.client.post<unknown>(
      `/learner/me/attempts/${attemptId}/assess`,
      {},
      { timeoutMs: 30_000 },
    );
    return parseAssessmentFeedback(raw);
  }
}
