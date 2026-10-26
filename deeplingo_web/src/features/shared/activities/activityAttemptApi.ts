import type { ApiClient } from "../../../lib/api/apiClient";
import { ApiError } from "../../../lib/api/errors";
import type { ActivityExecutionResult } from "../../../lib/api/dto";
import type { ActivityAnswer, AssessmentFeedback, AttemptReceipt } from "./activityModels";
import { parseActivityResult, parseAssessmentFeedback, parseAttemptReceipt } from "./activityModels";
import { PendingSubmissionStore } from "./pendingSubmissionStore";

// A25: the question was closed (skipped) and takes no new answer. On the Attempt POST this means
// no Attempt is stored under that submission id (a stored one is still returned as its receipt);
// on /execute or /assess it only says the question is closed. The client moves on, no error shown.
export function isActivityClosed(error: unknown): boolean {
  return error instanceof ApiError && error.kind === "conflict" && error.detail.message === "activity_closed";
}

export class ActivityAttemptApi {
  private context = "unscoped";
  private sessionId = "";
  constructor(private readonly client: ApiClient, private readonly pending = new PendingSubmissionStore()) {}
  setContext(context: string, sessionId = "") { this.context = context; this.sessionId = sessionId; }

  async submitAttempt(sessionActivityId: string, answer: ActivityAnswer, expectedPrincipal?: string): Promise<AttemptReceipt> {
    const context = this.context;
    const sessionId = this.sessionId;
    const principal = await this.client.currentPrincipal();
    if (expectedPrincipal && principal !== expectedPrincipal)
      throw new ApiError("unauthorized", 401, { message: "Authentication changed." });
    const item = await this.pending.prepare(principal, context, sessionActivityId, sessionId, answer);
    if (await this.client.currentPrincipal() !== principal)
      throw new ApiError("unauthorized", 401, { message: "Authentication changed." });
    if (item.attemptId) return { attemptId: item.attemptId };
    let raw: unknown;
    try {
      raw = await this.client.post<unknown>(
        `/learner/me/session-activities/${sessionActivityId}/attempts`,
        { raw_response: item.rawResponse, submission_id: item.submissionId },
      );
    } catch (error) {
      if (isActivityClosed(error)) await this.pending.discard(principal, context, item.submissionId);
      throw error;
    }
    if (await this.client.currentPrincipal() !== principal)
      throw new ApiError("unauthorized", 401, { message: "Authentication changed." });
    const receipt = parseAttemptReceipt(raw);
    await this.pending.receipt(principal, context, item.submissionId, receipt.attemptId);
    return receipt;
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
      if (!isActivityClosed(error)) throw error;
      // A closed question does not prove the earlier send was never stored: resend the original
      // submission. A refusal drops the pending answer (inside submitAttempt); a receipt means it was
      // stored, but a closed question is not assessed, so the pending answer is finished either way.
      if (this.context !== context) throw new ApiError("unauthorized", 401, { message: "Recovery scope changed." });
      const receipt = await this.submitAttempt(item.activityId, item.rawResponse, principal);
      await this.pending.complete(principal, receipt.attemptId);
      throw error;
    }
    const activity = parseActivityResult(execution);
    if (!activity || activity.sessionActivityId !== item.activityId || activity.payload.kind === "unknown")
      throw new ApiError("parse", null, { message: "Recovery activity changed." });
    if (this.context !== context) throw new ApiError("unauthorized", 401, { message: "Recovery scope changed." });
    const receipt = await this.submitAttempt(item.activityId, item.rawResponse, principal);
    return { activity, receipt, sessionId: item.sessionId };
  }

  async assessAttempt(attemptId: string): Promise<AssessmentFeedback> {
    const principal = await this.client.currentPrincipal();
    let raw: unknown;
    try {
      raw = await this.client.post<unknown>(
        `/learner/me/attempts/${attemptId}/assess`, {}, { timeoutMs: 30_000 },
      );
    } catch (error) {
      // A25: an Attempt left on a closed question is never assessed; nothing is left to retry.
      if (isActivityClosed(error)) await this.pending.complete(principal, attemptId);
      throw error;
    }
    if (await this.client.currentPrincipal() !== principal)
      throw new ApiError("unauthorized", 401, { message: "Authentication changed." });
    const feedback = parseAssessmentFeedback(raw);
    await this.pending.complete(principal, attemptId);
    return feedback;
  }
}
