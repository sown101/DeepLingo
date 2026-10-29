import type { ApiClient } from "../../lib/api/apiClient";
import { parsePlanItem, parseStudyPlan, type PlanItem, type StudyPlan } from "./planModels";

// Learners send only their local date and a choice per proposal; the server composes the plan.
export class PlanApi {
  constructor(private readonly client: ApiClient) {}

  async today(day: string): Promise<StudyPlan> {
    return parseStudyPlan(await this.client.get<unknown>("/learner/me/plan", { query: { day } }));
  }

  async accept(itemId: string): Promise<PlanItem> {
    return parsePlanItem(await this.client.post<unknown>(`/learner/me/plan/items/${encodeURIComponent(itemId)}/accept`, {}));
  }

  async dismiss(itemId: string): Promise<PlanItem> {
    return parsePlanItem(await this.client.post<unknown>(`/learner/me/plan/items/${encodeURIComponent(itemId)}/dismiss`, {}));
  }
}
