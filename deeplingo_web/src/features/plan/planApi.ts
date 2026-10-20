import type { ApiClient } from "../../lib/api/apiClient";
import { parsePlanItem, type PlanItem } from "./planModels";

// Learners send only a choice per proposal (ADR-021 G1/G4: the companion's follow-ups).
export class PlanApi {
  constructor(private readonly client: ApiClient) {}

  async accept(itemId: string): Promise<PlanItem> {
    return parsePlanItem(await this.client.post<unknown>(`/learner/me/plan/items/${encodeURIComponent(itemId)}/accept`, {}));
  }

  async dismiss(itemId: string): Promise<PlanItem> {
    return parsePlanItem(await this.client.post<unknown>(`/learner/me/plan/items/${encodeURIComponent(itemId)}/dismiss`, {}));
  }
}
