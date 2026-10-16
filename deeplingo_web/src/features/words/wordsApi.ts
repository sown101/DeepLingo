import type { ApiClient } from "../../lib/api/apiClient";
import {
  parseDictionarySearch,
  parseExamples,
  parseMyWord,
  parseMyWords,
  type DictionaryEntryResult,
  type ExampleSentence,
  type MyWord,
} from "./wordsModels";

export type SaveWordRequest =
  | { source: "lookup"; library_item_id: string; segment_id: string; start_codepoint: number; end_codepoint: number; sense_id: string | null }
  | { source: "dictionary"; language_code: string; entry_id: string; sense_id: string }
  | { source: "occurrence"; library_item_id: string; learning_object_id: string };

// Learners send selectors only (a lookup span, a dictionary sense or an occurrence);
// the server resolves the Concept. Nothing here can mark a word known (ADR-020).
export class WordsApi {
  constructor(private readonly client: ApiClient) {}

  async list(languageCode?: string): Promise<MyWord[]> {
    const query = languageCode ? `?language_code=${encodeURIComponent(languageCode)}` : "";
    return parseMyWords(await this.client.get<unknown>(`/learner/me/words${query}`));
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
