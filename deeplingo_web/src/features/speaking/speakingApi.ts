import type { ApiClient } from "../../lib/api/apiClient";
import { encodeWav } from "../../lib/audio/wav";
import {
  parseJamLive,
  parseJamReport,
  parseJamSession,
  parseJamTopics,
  parseShadowingAssessment,
  type JamLiveResult,
  type JamReport,
  type JamSession,
  type JamTopic,
  type ShadowingAssessment,
} from "./speakingModels";

const AUDIO_TIMEOUT_MS = 45_000;

// Learners send only selectors and raw audio; the backend chooses references,
// grades pronunciation and returns non-evidential practice feedback.
export class SpeakingApi {
  constructor(private readonly client: ApiClient) {}

  async assessShadowing(libraryItemId: string, segmentId: string, samples: Int16Array): Promise<ShadowingAssessment> {
    const form = new FormData();
    form.append("segment_id", segmentId);
    form.append("audio", encodeWav(samples), "attempt.wav");
    return parseShadowingAssessment(
      await this.client.postForm<unknown>(
        `/learner/me/library/videos/${encodeURIComponent(libraryItemId)}/shadowing/assessments`,
        form,
        { timeoutMs: AUDIO_TIMEOUT_MS },
      ),
      segmentId,
    );
  }

  async listJamTopics(): Promise<JamTopic[]> {
    return parseJamTopics(await this.client.get<unknown>("/learner/me/speaking/jam/topics"));
  }

  async startJam(topicId: string | null): Promise<JamSession> {
    return parseJamSession(
      await this.client.post<unknown>("/learner/me/speaking/jam/sessions", topicId ? { topic_id: topicId } : {}, {
        timeoutMs: AUDIO_TIMEOUT_MS,
      }),
    );
  }

  async sendJamChunk(session: JamSession, sequence: number, samples: Int16Array): Promise<JamLiveResult> {
    const form = new FormData();
    form.append("ticket", session.ticket);
    form.append("sequence", String(sequence));
    form.append("audio", encodeWav(samples), `chunk-${sequence}.wav`);
    return parseJamLive(
      await this.client.postForm<unknown>("/learner/me/speaking/jam/live", form, { timeoutMs: 20_000 }),
      sequence,
      new Set(session.hints.map((hint) => hint.id)),
    );
  }

  async finishJam(session: JamSession, samples: Int16Array): Promise<JamReport> {
    const form = new FormData();
    form.append("ticket", session.ticket);
    form.append("audio", encodeWav(samples), "jam.wav");
    return parseJamReport(
      await this.client.postForm<unknown>("/learner/me/speaking/jam/report", form, { timeoutMs: 60_000 }),
    );
  }
}
