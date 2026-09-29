import type { ApiClient } from "../../lib/api/apiClient";
import { ApiError } from "../../lib/api/errors";
import type { LearnerSkillState } from "../../lib/api/dto";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const SKILLS = ["listening", "reading", "vocabulary", "grammar", "speaking", "pronunciation"] as const;

export function parseSkillStates(raw: unknown): LearnerSkillState[] {
  if (!Array.isArray(raw)) {
    throw new ApiError("parse", null, { message: "Expected skill list" });
  }
  return raw.map((item) => {
    if (!item || typeof item !== "object" || Array.isArray(item)) {
      throw new ApiError("parse", null, { message: "Invalid learner skill state" });
    }
    const r = item as Record<string, unknown>;
    const score = r.score;
    const confidence = r.confidence;
    const version = r.version;
    const updatedAt = r.updated_at;
    if (
      typeof r.user_id !== "string" || !UUID_RE.test(r.user_id) ||
      typeof r.language_code !== "string" || !r.language_code ||
      typeof r.skill !== "string" || !(SKILLS as readonly string[]).includes(r.skill) ||
      typeof score !== "number" || !Number.isFinite(score) || score < 0 || score > 1 ||
      typeof confidence !== "number" || !Number.isFinite(confidence) || confidence < 0 || confidence > 1 ||
      typeof r.sample_count !== "number" || !Number.isSafeInteger(r.sample_count) || r.sample_count < 0 ||
      typeof version !== "number" || !Number.isSafeInteger(version) || version < 0 ||
      (updatedAt !== null && typeof updatedAt !== "string")
    ) {
      throw new ApiError("parse", null, { message: "Invalid learner skill state" });
    }
    return {
      user_id: r.user_id,
      language_code: r.language_code,
      skill: r.skill as LearnerSkillState["skill"],
      score,
      confidence,
      sample_count: r.sample_count,
      version,
      updated_at: updatedAt,
    };
  });
}

export class ProgressApi {
  constructor(private readonly client: ApiClient) {}

  async loadSkills(): Promise<LearnerSkillState[]> {
    return parseSkillStates(await this.client.get<unknown>("/learner/me/skills"));
  }
}
