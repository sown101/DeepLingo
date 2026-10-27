import type { ApiClient } from "../../lib/api/apiClient";
import type { LearnerLanguageProfile } from "../../lib/api/dto";
import { parseLanguageProfile } from "../onboarding/onboardingApi";
import {
  parseDictionarySearch,
  parseExamples,
  parseMyWord,
  parseMyWordsView,
  type DictionaryEntryResult,
  type ExampleSentence,
  type MyWord,
  type MyWordsView,
  type WordStatus,
} from "./wordsModels";

// `acknowledge_above_level` answers the one confirmation the server asks for a word above the
// learner's declared level; it never changes anything else.
export type SaveWordRequest =
  | { source: "lookup"; library_item_id: string; segment_id: string; start_codepoint: number; end_codepoint: number; sense_id: string | null; acknowledge_above_level?: boolean }
  | { source: "dictionary"; language_code: string; entry_id: string; sense_id: string; acknowledge_above_level?: boolean }
  | { source: "occurrence"; library_item_id: string; learning_object_id: string; acknowledge_above_level?: boolean };

export interface TargetSettings {
  learningLanguage: string;
  supportLanguage: string;
  declaredLevel: string | null; // null leaves it as it is; "" clears it
  dailyNewLimit: number | null; // null leaves it as it is
}

// Learners send selectors only (a lookup span, a dictionary sense or an occurrence);
// the server resolves the Concept. Nothing here can mark a word known.
export class WordsApi {
  constructor(private readonly client: ApiClient) {}

  async list(languageCode?: string, libraryItemId?: string): Promise<MyWordsView> {
    const params = new URLSearchParams();
    if (languageCode) params.set("language_code", languageCode);
    if (libraryItemId) params.set("library_item_id", libraryItemId);
    const query = params.size ? `?${params.toString()}` : "";
    return parseMyWordsView(await this.client.get<unknown>(`/learner/me/words${query}`));
  }

  // L1a: learn it now (beyond the daily gate), pause it, or send it back to the backlog.
  async setStatus(conceptId: string, status: Exclude<WordStatus, "known">): Promise<MyWord> {
    return parseMyWord(await this.client.put<unknown>(`/learner/me/words/${encodeURIComponent(conceptId)}/status`, { status }));
  }

  // The learner's own level and daily limit live on the language profile.
  async saveSettings(settings: TargetSettings): Promise<LearnerLanguageProfile> {
    const body: Record<string, unknown> = {
      learning_language: settings.learningLanguage,
      support_language: settings.supportLanguage,
    };
    if (settings.declaredLevel !== null) body.declared_level = settings.declaredLevel;
    if (settings.dailyNewLimit !== null) body.daily_new_limit = settings.dailyNewLimit;
    return parseLanguageProfile(await this.client.put<unknown>("/learner/me/language-profile", body));
  }

  async save(request: SaveWordRequest): Promise<MyWord> {
    return parseMyWord(await this.client.post<unknown>("/learner/me/words", request));
  }

  async remove(conceptId: string): Promise<void> {
    await this.client.request<unknown>("DELETE", `/learner/me/words/${encodeURIComponent(conceptId)}`);
  }

  async search(languageCode: string, query: string): Promise<DictionaryEntryResult[]> {
    const params = `language_code=${encodeURIComponent(languageCode)}&q=${encodeURIComponent(query)}`;
    return parseDictionarySearch(await this.client.get<unknown>(`/learner/me/dictionary/search?${params}`));
  }

  // Stored examples for one saved word; the server adds the dictionary example on first read.
  async examples(conceptId: string): Promise<ExampleSentence[]> {
    return parseExamples(await this.client.get<unknown>(`/learner/me/words/${encodeURIComponent(conceptId)}/examples`));
  }

  // Asks the server to write an example for a word that has none. No content is sent.
  async writeExample(conceptId: string): Promise<ExampleSentence[]> {
    return parseExamples(await this.client.post<unknown>(`/learner/me/words/${encodeURIComponent(conceptId)}/examples`, {}));
  }
}
