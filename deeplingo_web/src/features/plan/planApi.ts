import type { ApiClient } from "../../lib/api/apiClient";
import { parsePlanItem, parseStudyPlan, type PlanItem, type StudyPlan } from "./planModels";

// The first request of the day may wait for the plan's wording to be written.
const PLAN_TIMEOUT_MS = 20_000;

// Learners send only their local date and a choice per proposal (ADR-021 G1).
export class PlanApi {
  constructor(private readonly client: ApiClient) {}

  async today(day: string): Promise<StudyPlan> {
    return parseStudyPlan(
      await this.client.get<unknown>(`/learner/me/plan?day=${encodeURIComponent(day)}`, { timeoutMs: PLAN_TIMEOUT_MS }),
    );
  }

  async accept(itemId: string): Promise<PlanItem> {
    return parsePlanItem(await this.client.post<unknown>(`/learner/me/plan/items/${encodeURIComponent(itemId)}/accept`, {}));
  }

  async dismiss(itemId: string): Promise<PlanItem> {
    return parsePlanItem(await this.client.post<unknown>(`/learner/me/plan/items/${encodeURIComponent(itemId)}/dismiss`, {}));
  }
}
