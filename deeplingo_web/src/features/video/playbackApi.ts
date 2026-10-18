import type { ApiClient } from "../../lib/api/apiClient";
import { ApiError } from "../../lib/api/errors";
import type { ConceptInteractionView, PlayableVideo, VideoTranscriptView, WordLookupView } from "../../lib/api/dto";
import {
  parseConceptInteractionView,
  parsePlayableVideo,
  parseVideoTranscriptView,
  parseWordLookupView,
} from "./videoModels";
import { parseVideoWorkspace, type VideoWorkspaceView } from "./workspace/workspaceModels";

export class PlaybackApi {
  constructor(private readonly client: ApiClient) {}

  async getPlayableVideo(libraryItemId: string): Promise<PlayableVideo> {
    return parsePlayableVideo(
      await this.client.get<unknown>(`/learner/me/library/videos/${libraryItemId}/playback`),
    );
  }

  async getTranscript(libraryItemId: string): Promise<VideoTranscriptView> {
    return parseVideoTranscriptView(
      await this.client.get<unknown>(`/learner/me/library/videos/${libraryItemId}/transcript`),
    );
  }

  // Meaning of any span the learner selects; the server derives the text from the segment.
  async lookup(
    libraryItemId: string,
    segment: { segment_id: string; text: string },
    span: { start: number; end: number },
  ): Promise<WordLookupView> {
    return parseWordLookupView(
      await this.client.post<unknown>(`/learner/me/library/videos/${libraryItemId}/lookup`, {
        segment_id: segment.segment_id,
        start_codepoint: span.start,
        end_codepoint: span.end,
      }),
      segment.text,
    );
  }

  // M1 S1: saved watch position and study region of this Library item.
  async getWorkspace(libraryItemId: string): Promise<VideoWorkspaceView> {
    return parseVideoWorkspace(
      await this.client.get<unknown>(`/learner/me/library/videos/${libraryItemId}/workspace`),
      libraryItemId,
    );
  }

  // A resume point only; the server bounds it to the video and never treats it as progress.
  async saveWatchPosition(libraryItemId: string, positionMs: number, options: { keepalive?: boolean } = {}): Promise<VideoWorkspaceView> {
    return parseVideoWorkspace(
      await this.client.put<unknown>(
        `/learner/me/library/videos/${libraryItemId}/workspace/position`,
        { position_ms: Math.max(0, Math.round(positionMs)) },
        { keepalive: options.keepalive },
      ),
      libraryItemId,
    );
  }

  // Segment IDs select the range; the server checks them against its current transcript.
  async saveStudyRegion(libraryItemId: string, startSegmentId: string, endSegmentId: string): Promise<VideoWorkspaceView> {
    return parseVideoWorkspace(
      await this.client.put<unknown>(`/learner/me/library/videos/${libraryItemId}/workspace/region`, {
        start_segment_id: startSegmentId,
        end_segment_id: endSegmentId,
      }),
      libraryItemId,
    );
  }

  async getConcept(libraryItemId: string, learningObjectId: string): Promise<ConceptInteractionView> {
    return parseConceptInteractionView(
      await this.client.get<unknown>(
        `/learner/me/library/videos/${libraryItemId}/learning-objects/${learningObjectId}/concept`,
      ),
    );
  }
}

export function youtubeIdFromUrl(rawUrl: string): string | null {
  const YOUTUBE_ID = /^[A-Za-z0-9_-]{11}$/;
  let url: URL;
  try {
    url = new URL(rawUrl.trim());
  } catch {
    return null;
  }
  const host = url.hostname.replace(/^www\./, "");
  if (host === "youtu.be") {
    const id = url.pathname.slice(1).split("/")[0];
    return YOUTUBE_ID.test(id) ? id : null;
  }
  if (host.endsWith("youtube.com") || host.endsWith("youtube-nocookie.com")) {
    const v = url.searchParams.get("v");
    if (v && YOUTUBE_ID.test(v)) return v;
    const segments = url.pathname.split("/").filter(Boolean);
    const marker = segments.findIndex((s) => s === "shorts" || s === "embed" || s === "live");
    if (marker >= 0 && segments[marker + 1] && YOUTUBE_ID.test(segments[marker + 1])) {
      return segments[marker + 1];
    }
  }
  return null;
}

export { ApiError };
