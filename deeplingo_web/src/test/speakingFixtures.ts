// Shared speaking-practice API fixtures for tests.

const SEGMENT = "11111111-2222-3333-4444-555555555555";

export const shadowingPayload = {
  library_item_id: "aaaaaaaa-2222-3333-4444-555555555555",
  segment_id: SEGMENT,
  language_code: "en",
  reference_text: "Before the leaves fall.",
  recognized_text: "Before the leaves fall.",
  band: "good",
  scores: { pronunciation: 82.3, accuracy: 75, fluency: 95, completeness: 79, prosody: null },
  words: [
    { word: "before", accuracy: 97, error_type: "none", start_ms: 80, end_ms: 510, phonemes: [{ phoneme: "b", accuracy: 81 }] },
    { word: "leaves", accuracy: 40, error_type: "mispronunciation", start_ms: 520, end_ms: 820, phonemes: [] },
  ],
  attempt_duration_ms: 2000,
  reference_duration_ms: 3000,
  spoken_duration_ms: 740,
};

export const sessionPayload = {
  ticket: "header.payload.signature",
  expires_at: "2026-10-05T10:00:00Z",
  language_code: "en",
  support_language_code: "vi",
  topic: { id: "nature-season", title: "Mùa bạn thích nhất", prompt: "What is your favourite season?", idea_starters: ["Name it."] },
  hints: [
    { id: "h-prefer", text: "prefer", kind: "vocabulary", meaning: "thích hơn", tip: "Dùng khi so sánh.", example: "I prefer autumn.", source: "practiced" },
    { id: "h-usually", text: "usually", kind: "vocabulary", meaning: null, tip: null, example: null, source: "from_video" },
  ],
  extra_phrases: [{ text: "golden leaves", meaning: "lá vàng" }],
  duration_seconds: 60,
  chunk_seconds: 6,
  hint_source: "coach",
};

export const reportPayload = {
  topic: { id: "nature-season", title: "Mùa bạn thích nhất", prompt: "Describe your favourite season." },
  transcript: "In autumn they turns red and I usually walk",
  metrics: { duration_ms: 60000, speech_ms: 52000, word_count: 110, words_per_minute: 120, filler_count: 2, long_pause_count: 1, longest_pause_ms: 2400 },
  used_hint_ids: ["h-usually"],
  hint_count: 2,
  feedback_status: "ready",
  summary: "Bạn nói rất tự nhiên.",
  strengths: ["Ý rõ ràng"],
  corrections: [{ quote: "they turns", better: "they turn", explanation: "Chủ ngữ số nhiều.", kind: "grammar" }],
  missed_opportunities: [{ hint_id: "h-prefer", text: "prefer", example: "I prefer autumn." }],
  on_topic: true,
  pronunciation: { band: "excellent", scores: { pronunciation: 91, accuracy: 90, fluency: 92, completeness: 100, prosody: 88 }, weak_words: [] },
};
