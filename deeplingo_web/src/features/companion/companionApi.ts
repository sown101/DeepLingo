import type { ApiClient } from "../../lib/api/apiClient";
import { encodeWav } from "../../lib/audio/wav";
import {
  parseAgentConsent,
  parseAgentSignals,
  parseAgentMemory,
  parseAgentStudyRequests,
  parseTranscriptConsent,
  parseTranscriptPage,
  parseCompanionTurn,
  parseCompanionFeedback,
  parseRoleplayScenarios,
  type CompanionFeedback,
  type AgentConsent,
  type AgentSignal,
  type AgentMemoryItem,
  type AgentStudyRequest,
  type CompanionEntry,
  type CompanionRequest,
  type CompanionTurn,
  type TranscriptConsent,
  type TranscriptPage,
} from "./companionModels";
import { localDay } from "../plan/planModels";

// Transcription, the model turn and speech synthesis run in one request.
const TURN_TIMEOUT_MS = 45_000;

// Learners send only an entry point, selectors, the signed session ticket and raw
// audio; the backend builds the conversation context.
export class CompanionApi {
  constructor(private readonly client: ApiClient) {}

  async scenarios() { return parseRoleplayScenarios(await this.client.get<unknown>("/learner/me/companion/scenarios")); }

  async start(entry: CompanionEntry, libraryItemId: string | null, context?: { segment_id?: string; topic_id?: string; scenario_id?: string; swap_roles?: boolean }): Promise<CompanionTurn> {
    const body = entry === "video" && libraryItemId ? { entry, library_item_id: libraryItemId } : { entry };
    return parseCompanionTurn(
      await this.client.post<unknown>("/learner/me/companion/sessions", { ...body, ...context }, { timeoutMs: TURN_TIMEOUT_MS }),
    );
  }

  async turn(sessionTicket: string, samples: Int16Array): Promise<CompanionTurn> {
    const form = new FormData();
    form.append("session_ticket", sessionTicket);
    form.append("audio", encodeWav(samples), "turn.wav");
    // Names today's plan, so a closing turn can add next steps to it.
    form.append("day", localDay());
    return parseCompanionTurn(
      await this.client.postForm<unknown>("/learner/me/companion/turns", form, { timeoutMs: TURN_TIMEOUT_MS }),
    );
  }

  /** A typed turn, when the microphone is unavailable: the same conversation, without audio. */
  async turnText(sessionTicket: string, text: string): Promise<CompanionTurn> {
    const form = new FormData();
    form.append("session_ticket", sessionTicket);
    form.append("text", text);
    form.append("day", localDay());
    return parseCompanionTurn(
      await this.client.postForm<unknown>("/learner/me/companion/turns", form, { timeoutMs: TURN_TIMEOUT_MS }),
    );
  }

  /** A help button in the text conversation (hint, explain, natural, suggest), with the learner's words or without. */
  async turnRequest(sessionTicket: string, request: CompanionRequest, text?: string): Promise<CompanionTurn> {
    const form = new FormData();
    form.append("session_ticket", sessionTicket);
    form.append("request", request);
    if (text) form.append("text", text);
    form.append("day", localDay());
    return parseCompanionTurn(
      await this.client.postForm<unknown>("/learner/me/companion/turns", form, { timeoutMs: TURN_TIMEOUT_MS }),
    );
  }

  /** The learner left: the server closes the conversation and adds its follow-ups to today's plan. */
  async finish(sessionTicket: string): Promise<CompanionFeedback> {
    const form = new FormData();
    form.append("session_ticket", sessionTicket);
    form.append("day", localDay());
    return parseCompanionFeedback(await this.client.postForm<unknown>("/learner/me/companion/finish", form, { timeoutMs: TURN_TIMEOUT_MS }));
  }

  async getAgentConsent(): Promise<AgentConsent> {
    return parseAgentConsent(await this.client.get<unknown>("/learner/me/agent/consent"));
  }

  /** One consent for every voice conversation; the learner can revoke it at any time. */
  async setAgentConsent(granted: boolean): Promise<AgentConsent> {
    return parseAgentConsent(await this.client.put<unknown>("/learner/me/agent/consent", { granted }));
  }

  async getAgentSignals(): Promise<AgentSignal[]> {
    return parseAgentSignals(await this.client.get<unknown>("/learner/me/agent/signals"));
  }

  async deleteAgentSignal(signalId: string): Promise<void> {
    await this.client.request<unknown>("DELETE", `/learner/me/agent/signals/${encodeURIComponent(signalId)}`);
  }

  async deleteAllAgentSignals(): Promise<void> {
    await this.client.request<unknown>("DELETE", "/learner/me/agent/signals");
  }

  /** What the agent remembers across conversations (goals, interests, recurring mistakes, promises). */
  async getAgentMemory(): Promise<AgentMemoryItem[]> {
    return parseAgentMemory(await this.client.get<unknown>("/learner/me/agent/memory"));
  }

  async deleteAgentMemoryItem(memoryId: string): Promise<void> {
    await this.client.request<unknown>("DELETE", `/learner/me/agent/memory/${encodeURIComponent(memoryId)}`);
  }

  async deleteAllAgentMemory(): Promise<void> {
    await this.client.request<unknown>("DELETE", "/learner/me/agent/memory");
  }

  /** Practice Tata asked for again in this language, open only. */
  async getStudyRequests(language: string, support: string): Promise<AgentStudyRequest[]> {
    const query = new URLSearchParams({ language, support });
    return parseAgentStudyRequests(await this.client.get<unknown>(`/learner/me/agent/study-requests?${query}`));
  }

  async dismissStudyRequest(requestId: string): Promise<void> {
    await this.client.request<unknown>("POST", `/learner/me/study-requests/${encodeURIComponent(requestId)}/dismiss`);
  }

  /** FR-3.11: a second consent, separate from voice, to keep spoken turns as text. Off until the learner allows it. */
  async getTranscriptConsent(): Promise<TranscriptConsent> {
    return parseTranscriptConsent(await this.client.get<unknown>("/learner/me/agent/transcripts/consent"));
  }

  async setTranscriptConsent(granted: boolean): Promise<TranscriptConsent> {
    return parseTranscriptConsent(await this.client.put<unknown>("/learner/me/agent/transcripts/consent", { granted }));
  }

  async getTranscripts(before?: string | null): Promise<TranscriptPage> {
    const query = before ? `?before=${encodeURIComponent(before)}` : "";
    return parseTranscriptPage(await this.client.get<unknown>(`/learner/me/agent/transcripts${query}`));
  }

  async deleteTranscript(transcriptId: string): Promise<void> {
    await this.client.request<unknown>("DELETE", `/learner/me/agent/transcripts/${encodeURIComponent(transcriptId)}`);
  }

  async deleteAllTranscripts(): Promise<void> {
    await this.client.request<unknown>("DELETE", "/learner/me/agent/transcripts");
  }
}
