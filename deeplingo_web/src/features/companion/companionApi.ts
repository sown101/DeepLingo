import type { ApiClient } from "../../lib/api/apiClient";
import { encodeWav } from "../../lib/audio/wav";
import { parseCompanionTurn, type CompanionEntry, type CompanionTurn } from "./companionModels";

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
    return parseCompanionTurn(
      await this.client.postForm<unknown>("/learner/me/companion/turns", form, { timeoutMs: TURN_TIMEOUT_MS }),
    );
  }
}
