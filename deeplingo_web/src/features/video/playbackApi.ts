import type { ApiClient } from "../../lib/api/apiClient";
import { ApiError } from "../../lib/api/errors";
import type { ConceptInteractionView, PlayableVideo, VideoTranscriptView } from "../../lib/api/dto";
import {
  parseConceptInteractionView,
  parsePlayableVideo,
  parseVideoTranscriptView,
} from "./videoModels";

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
