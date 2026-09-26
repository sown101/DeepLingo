import type { ApiClient } from "../../lib/api/apiClient";
import { ApiError } from "../../lib/api/errors";
import type { Language, LearnerLanguageProfile } from "../../lib/api/dto";

export interface LanguageSelection {
  learningLanguageCode: string;
  supportLanguageCode: string;
}

export function parseLanguages(raw: unknown): Language[] {
  if (!Array.isArray(raw)) {
    throw new ApiError("parse", null, { message: "Invalid languages response" });
  }
  return raw.map((item) => {
    if (!item || typeof item !== "object") {
      throw new ApiError("parse", null, { message: "Invalid languages response" });
    }
    const r = item as Record<string, unknown>;
    return {
      code: typeof r.code === "string" ? r.code : "",
      name_en: typeof r.name_en === "string" ? r.name_en : "",
      name_native: typeof r.name_native === "string" ? r.name_native : "",
      script: typeof r.script === "string" ? r.script : "",
      is_active: r.is_active === true,
      display_order: typeof r.display_order === "number" ? r.display_order : 0,
    };
  });
}

export function parseLanguageProfile(raw: unknown): LearnerLanguageProfile {
  if (!raw || typeof raw !== "object") {
    throw new ApiError("parse", null, { message: "Invalid language profile response" });
  }
  const r = raw as Record<string, unknown>;
  return {
    learning_language: typeof r.learning_language === "string" ? r.learning_language : null,
    support_language: typeof r.support_language === "string" ? r.support_language : null,
    is_complete: r.is_complete === true,
  };
}

export class OnboardingApi {
  constructor(private readonly client: ApiClient) {}

  async loadProfile(): Promise<LearnerLanguageProfile> {
    return parseLanguageProfile(await this.client.get<unknown>("/learner/me/language-profile"));
  }

  async loadLanguages(): Promise<Language[]> {
    return parseLanguages(await this.client.get<unknown>("/languages"));
  }

  async saveProfile(selection: LanguageSelection): Promise<LearnerLanguageProfile> {
    await this.client.post<unknown>("/learner/me/initialize", {
      language_codes: [selection.learningLanguageCode],
      create_profile: true,
    });
    return parseLanguageProfile(
      await this.client.put<unknown>("/learner/me/language-profile", {
        learning_language: selection.learningLanguageCode,
        support_language: selection.supportLanguageCode,
      }),
    );
  }
}
