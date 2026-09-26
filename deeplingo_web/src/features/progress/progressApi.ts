import type { ApiClient } from "../../lib/api/apiClient";
import { ApiError } from "../../lib/api/errors";
import type { LearnerSkillState } from "../../lib/api/dto";

export function parseSkillStates(raw: unknown): LearnerSkillState[] {
  if (!Array.isArray(raw)) {
    throw new ApiError("parse", null, { message: "Expected skill list" });
  }
  return raw.map((item) => {
    if (!item || typeof item !== "object") {
      throw new ApiError("parse", null, { message: "Invalid learner skill state" });
    }
    const r = item as Record<string, unknown>;
    const score = r.score;
    const confidence = r.confidence;
    if (
      typeof r.language_code !== "string" || !r.language_code ||
      typeof r.skill !== "string" ||
      typeof score !== "number" || !Number.isFinite(score) || score < 0 || score > 1 ||
      typeof confidence !== "number" || !Number.isFinite(confidence) || confidence < 0 || confidence > 1 ||
      typeof r.sample_count !== "number" || !Number.isInteger(r.sample_count) || r.sample_count < 0
    ) {
      throw new ApiError("parse", null, { message: "Invalid learner skill state" });
    }
    return {
      user_id: typeof r.user_id === "string" ? r.user_id : "",
      language_code: r.language_code,
      skill: r.skill as LearnerSkillState["skill"],
      score,
      confidence,
      sample_count: r.sample_count,
      version: typeof r.version === "number" ? r.version : 0,
      updated_at: typeof r.updated_at === "string" ? r.updated_at : null,
    };
  });
}

export class ProgressApi {
  constructor(private readonly client: ApiClient) {}

  async loadSkills(): Promise<LearnerSkillState[]> {
    return parseSkillStates(await this.client.get<unknown>("/learner/me/skills"));
  }
}
