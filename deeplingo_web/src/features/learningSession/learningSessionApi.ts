import type { ApiClient } from "../../lib/api/apiClient";
import { ApiError } from "../../lib/api/errors";

// Words the learner took out of review (the "skip" list the Flutter app still writes). The review decks leave these
// words out; the notebook can bring one back. Quick review sessions themselves are gone from the web (phase 2).
export class LearningSessionApi {
  constructor(private readonly client: ApiClient) {}

  // The skipped words, including ones only looked up (never saved), so each can be added back.
  async listQuickReviewSkips(): Promise<{ conceptIds: string[]; words: { conceptId: string; text: string }[] }> {
    const raw = await this.client.get<unknown>("/learner/me/quick-review/skips");
    const r = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : null;
    const words = r && Array.isArray(r.words) ? r.words : [];
    if (!r || !Array.isArray(r.concept_ids) || !r.concept_ids.every((id) => typeof id === "string")
        || !words.every((w) => w && typeof w === "object" && typeof (w as Record<string, unknown>).concept_id === "string"
                               && typeof (w as Record<string, unknown>).text === "string")) {
      throw new ApiError("parse", null, { message: "Invalid skips response" });
    }
    return {
      conceptIds: r.concept_ids as string[],
      words: (words as Record<string, string>[]).map((w) => ({ conceptId: w.concept_id, text: w.text })),
    };
  }

  async restoreQuickReviewWord(conceptId: string): Promise<void> {
    await this.client.request<unknown>("DELETE", `/learner/me/quick-review/skips/${encodeURIComponent(conceptId)}`);
  }
}
