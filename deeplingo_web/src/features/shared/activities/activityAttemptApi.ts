import type { ApiClient } from "../../../lib/api/apiClient";
import { ApiError } from "../../../lib/api/errors";
import type { ActivityExecutionResult } from "../../../lib/api/dto";
import type { ActivityAnswer, AssessmentFeedback } from "./activityModels";
import { parseActivityResult, parseAssessmentFeedback } from "./activityModels";
import { PendingSubmissionStore } from "./pendingSubmissionStore";

// A25: the question was closed (skipped) and takes no new answer. On the answer POST this means nothing is
// stored under that submission id (a stored answer is still returned as its result); on /execute it only says
// the question is closed. The client moves on, no error shown.
export function isActivityClosed(error: unknown): boolean {
  return error instanceof ApiError && error.kind === "conflict" && error.detail.message === "activity_closed";
}

// B4.2: the first graded answer closes a question, so another answer to it (another tab, a replaced pending
// record) is refused for good. The client moves on as well.
export function isActivityFinished(error: unknown): boolean {
  return isActivityClosed(error) ||
    (error instanceof ApiError && error.kind === "conflict" && error.detail.message === "activity_answered");
}

export class ActivityAttemptApi {
  private context = "unscoped";
  private sessionId = "";
  constructor(private readonly client: ApiClient, private readonly pending = new PendingSubmissionStore()) {}
  setContext(context: string, sessionId = "") { this.context = context; this.sessionId = sessionId; }

  // One step: the server grades the answer from its stored key and stores it. The submission id is persisted
  // BEFORE the POST, so a lost response is recovered by resending the SAME id (the server replays its result).
  async submitAnswer(sessionActivityId: string, answer: ActivityAnswer, expectedPrincipal?: string): Promise<AssessmentFeedback> {
    const context = this.context;
    const sessionId = this.sessionId;
    const principal = await this.client.currentPrincipal();
    if (expectedPrincipal && principal !== expectedPrincipal)
      throw new ApiError("unauthorized", 401, { message: "Authentication changed." });
    const item = await this.pending.prepare(principal, context, sessionActivityId, sessionId, answer);
    if (await this.client.currentPrincipal() !== principal)
      throw new ApiError("unauthorized", 401, { message: "Authentication changed." });
    let raw: unknown;
    try {
      raw = await this.client.post<unknown>(
        `/learner/me/session-activities/${sessionActivityId}/answer`,
        { raw_response: item.rawResponse, submission_id: item.submissionId },
        { timeoutMs: 30_000 },
      );
    } catch (error) {
      if (isActivityFinished(error)) await this.pending.discard(principal, context, item.submissionId);
      throw error;
    }
    if (await this.client.currentPrincipal() !== principal)
      throw new ApiError("unauthorized", 401, { message: "Authentication changed." });
    const feedback = parseAssessmentFeedback(raw);
    await this.pending.discard(principal, context, item.submissionId);
    return feedback;
  }

  async recoverPending() {
    const context = this.context;
    const principal = await this.client.currentPrincipal();
    const item = await this.pending.read(principal, context);
    if (!item) return null;
    let execution: ActivityExecutionResult;
    try {
      execution = await this.client.get<ActivityExecutionResult>(`/learner/me/session-activities/${item.activityId}/execute`);
    } catch (error) {
      // A closed question takes no answer: the pending one is finished, whether or not the earlier send was stored.
      if (isActivityClosed(error)) await this.pending.discard(principal, context, item.submissionId);
      throw error;
    }
    const activity = parseActivityResult(execution);
    if (!activity || activity.sessionActivityId !== item.activityId || activity.payload.kind === "unknown")
      throw new ApiError("parse", null, { message: "Recovery activity changed." });
    if (this.context !== context) throw new ApiError("unauthorized", 401, { message: "Recovery scope changed." });
    const feedback = await this.submitAnswer(item.activityId, item.rawResponse, principal);
    return { activity, feedback, sessionId: item.sessionId };
  }
}
