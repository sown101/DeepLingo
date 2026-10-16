import type { ApiClient } from "../../lib/api/apiClient";
import { encodeWav } from "../../lib/audio/wav";
import {
  parseCompanionMemory,
  parseCompanionTurn,
  type CompanionEntry,
  type CompanionMemory,
  type CompanionTurn,
} from "./companionModels";
import { localDay } from "../plan/planModels";

// Transcription, the model turn and speech synthesis run in one request.
const TURN_TIMEOUT_MS = 45_000;

// Learners send only an entry point, selectors, the signed session ticket and raw
// audio; the backend builds the conversation context (ADR-018).
export class CompanionApi {
  constructor(private readonly client: ApiClient) {}

  async start(entry: CompanionEntry, libraryItemId: string | null): Promise<CompanionTurn> {
    const body = entry === "video" && libraryItemId ? { entry, library_item_id: libraryItemId } : { entry };
    return parseCompanionTurn(
      await this.client.post<unknown>("/learner/me/companion/sessions", body, { timeoutMs: TURN_TIMEOUT_MS }),
    );
  }

  async turn(sessionTicket: string, samples: Int16Array): Promise<CompanionTurn> {
    const form = new FormData();
    form.append("session_ticket", sessionTicket);
    form.append("audio", encodeWav(samples), "turn.wav");
    // Names today's plan, so a closing turn can add next steps to it (ADR-021 G4).
    form.append("day", localDay());
    return parseCompanionTurn(
      await this.client.postForm<unknown>("/learner/me/companion/turns", form, { timeoutMs: TURN_TIMEOUT_MS }),
    );
  }

  /** The learner left: lets the server keep memory notes if they allowed it. */
  async finish(sessionTicket: string): Promise<void> {
    const form = new FormData();
    form.append("session_ticket", sessionTicket);
    form.append("day", localDay());
    await this.client.postForm<unknown>("/learner/me/companion/finish", form, { timeoutMs: TURN_TIMEOUT_MS });
  }

  async getMemory(): Promise<CompanionMemory> {
    return parseCompanionMemory(await this.client.get<unknown>("/learner/me/companion/memory"));
  }

  /** Turning memory off deletes every note on the server. */
  async setMemoryEnabled(enabled: boolean): Promise<CompanionMemory> {
    return parseCompanionMemory(await this.client.put<unknown>("/learner/me/companion/memory/settings", { enabled }));
  }

  /** The learner corrects a note (ADR-021 G3); the server cleans and bounds the text. */
  async editMemoryNote(noteId: string, text: string): Promise<void> {
    await this.client.request<unknown>("PATCH", `/learner/me/companion/memory/${encodeURIComponent(noteId)}`, {
      body: { text },
    });
  }

  async deleteMemoryNote(noteId: string): Promise<void> {
    await this.client.request<unknown>("DELETE", `/learner/me/companion/memory/${encodeURIComponent(noteId)}`);
  }

  async deleteAllMemory(): Promise<void> {
    await this.client.request<unknown>("DELETE", "/learner/me/companion/memory");
  }
}
