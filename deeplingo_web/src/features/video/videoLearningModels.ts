import type { VideoTranscriptView } from "../../lib/api/dto";

export interface VideoWordCandidate {
  learningObjectId: string;
  expression: string;
  sentence: string;
  startMs: number;
}

export function videoWordCandidates(transcript: VideoTranscriptView | undefined): VideoWordCandidate[] {
  const seen = new Set<string>(), candidates: VideoWordCandidate[] = [];
  for (const segment of transcript?.segments ?? []) {
    const points = Array.from(segment.text);
    for (const item of segment.learning_objects) {
      if (seen.has(item.learning_object_id) || item.start_codepoint < 0 || item.end_codepoint > points.length
        || item.end_codepoint <= item.start_codepoint) continue;
      const expression = points.slice(item.start_codepoint, item.end_codepoint).join("").trim();
      if (!expression) continue;
      seen.add(item.learning_object_id);
      candidates.push({ learningObjectId: item.learning_object_id, expression, sentence: segment.text, startMs: segment.start_ms });
    }
  }
  return candidates;
}
