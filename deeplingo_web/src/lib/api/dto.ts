// Learner-safe DTO contracts extracted from backend domain models.
// No authority fields (expected answers, mastery, review state, provider
// diagnostics) are modeled; unknown fields are ignored defensively.

export type Uuid = string;

export type ProcessingStatus = "pending" | "processing" | "ready" | "failed";
export type LearningPreparationStatus =
  | "not_started"
  | "processing"
  | "ready"
  | "no_content"
  | "failed";

export type FailureCode =
  | "invalid_video_url"
  | "video_unavailable"
  | "transcript_unavailable"
  | "unsupported_content"
  | "processing_failed";

export interface LibraryVideoFailure {
  code: FailureCode;
  retryable: boolean;
  message: string;
}

export interface LibraryVideoSummary {
  library_item_id: string;
  video_id: string;
  title: string;
  thumbnail_url: string | null;
  duration_ms: number | null;
  source: string;
  processing_status: ProcessingStatus;
  learning_status: LearningPreparationStatus;
  learning_object_count: number;
  learning_prepared_language_code: string | null;
  language_code: string;
  added_at: string;
  failure: LibraryVideoFailure | null;
}

export interface LibraryVideoDetail extends LibraryVideoSummary {
  description: string | null;
  transcript_available: boolean;
}

export interface LearnerVideoImportResponse {
  command_status: string;
  item: LibraryVideoDetail;
}

export interface PlayableVideo {
  library_item_id: string;
  video_id: string;
  provider: "youtube";
  external_video_id: string;
  title: string;
  language_code: string;
  duration_ms: number | null;
}

export interface SegmentTranslationView {
  language_code: string;
  text: string;
}

export interface SegmentRomanizationView {
  system: string;
  text: string;
}

export interface LearningObjectOccurrenceView {
  learning_object_id: string;
  start_codepoint: number;
  end_codepoint: number;
}

export interface TranscriptSegmentView {
  segment_id: string;
  sequence: number;
  text: string;
  start_ms: number;
  end_ms: number;
  translation: SegmentTranslationView | null;
  romanizations: SegmentRomanizationView[];
  learning_objects: LearningObjectOccurrenceView[];
}

export interface VideoTranscriptView {
  library_item_id: string;
  language_code: string;
  translation_language_code: string | null;
  segments: TranscriptSegmentView[];
}

// ADR-017: "dictionary" only when the meaning was translated from a credited dictionary sense.
export type MeaningProvenance = "dictionary" | "unverified";

export interface DictionarySenseView {
  headword: string;
  reading: string | null;
  part_of_speech: string | null;
  definition: string;
  source_name: string;
  source_url: string;
  license_name: string;
  license_url: string;
}

export interface ConceptInteractionView {
  library_item_id: string;
  learning_object_id: string;
  expression: string;
  occurrence_text: string;
  source_segment_text: string;
  start_codepoint: number;
  end_codepoint: number;
  learning_language_code: string;
  support_language_code: string;
  contextual_meaning: string;
  explanation: string | null;
  meaning_provenance: MeaningProvenance;
  dictionary_sense: DictionarySenseView | null;
}

export type ActivityType =
  | "watch"
  | "notice"
  | "mcq"
  | "cloze"
  | "dictation"
  | "recall"
  | "translation"
  | "sentence_build"
  | "speaking"
  | "shadowing"
  | "roleplay"
  | "review";

export interface AudioExecutionPayload {
  kind: "source_media_window";
  provider: string;
  external_video_id: string;
  start_ms: number;
  end_ms: number;
  watch_url: string | null;
}

// M1 S7d: where a Quick review sentence can be seen again ("Xem ngữ cảnh"); never the answer.
export type McqContext =
  | { kind: "video"; library_item_id: string; start_ms: number }
  | { kind: "example"; source_kind: string };

export interface McqExecution {
  question: string;
  options: string[];
  context?: McqContext | null;
}

export interface ClozeExecution {
  cloze_text: string;
}

export interface DictationExecution {
  audio: AudioExecutionPayload;
  start_ms: number;
  end_ms: number;
  prompt: string;
}

export interface TranslationExecution {
  instruction: string;
  source_text: string;
  target_text: string;
  response_language: string;
}

export interface SentenceBuildExecution {
  instruction: string;
  target_expression: string;
  meaning_hint: string;
  response_language: string;
}

export interface ActivityExecution {
  session_activity_id: string;
  activity_type: ActivityType;
  learning_object_id: string | null;
  language_code: string;
  execution: unknown;
}

export interface ActivityExecutionResult {
  status: string;
  activity: ActivityExecution | null;
  reason: string | null;
  metadata: Record<string, unknown>;
}

export interface VideoLearningSessionStart {
  session_id: string;
  session_type: string;
  status: string;
  created: boolean;
  activity_count: number;
  next_session_activity_id: string | null;
}

export interface VideoLearningSessionNext {
  session_id: string;
  status: string;
  activity_count: number;
  completed_count: number;
  current_activity: ActivityExecutionResult | null;
  // Known checks only (ADR-020): whether the finished check marked the word known.
  known?: boolean | null;
}

export interface AttemptRecord {
  attempt_id: string;
  session_activity_id: string;
  attempt_number: number;
  activity_type: ActivityType;
  status: string;
  submitted_at: string | null;
}

export interface AttemptSubmissionResult {
  status: string;
  attempt: AttemptRecord;
  metadata: Record<string, unknown>;
}

export type LearnerAssessmentStatus = "assessed" | "unassessed";
export type LearnerAssessmentOutcome = "correct" | "incorrect" | "partial" | "uncertain";

export interface LearnerAssessmentFeedback {
  status: LearnerAssessmentStatus;
  outcome: LearnerAssessmentOutcome | null;
  correct: boolean | null;
  score: number | null;
  feedback_text: string | null;
}

export type ReviewMode =
  | "concept_to_meaning"
  | "meaning_to_concept"
  | "audio_to_text"
  | "text_to_meaning"
  | "production_prompt"
  | "shadowing_prompt";

export interface ReviewQueuePreview {
  available_count: number;
  due_count: number;
  overdue_count: number;
  new_count: number;
}

export interface ReviewSessionProgress {
  total: number;
  completed: number;
  pending: number;
  ready: number;
  failed: number;
  remaining: number;
  current_position: number | null;
}

export interface ReviewSessionState {
  status: "nothing_due" | "active" | "completed" | "materialization_failed";
  progress: ReviewSessionProgress;
  session: { id: string } | null;
  current_activity: ActivityExecutionResult | null;
  created?: boolean;
  messages?: string[];
}

export type SkillType =
  | "listening"
  | "reading"
  | "vocabulary"
  | "grammar"
  | "speaking"
  | "pronunciation";

export interface LearnerSkillState {
  user_id: string;
  language_code: string;
  skill: SkillType;
  score: number;
  confidence: number;
  sample_count: number;
  version: number;
  updated_at: string | null;
}

export interface Language {
  code: string;
  name_en: string;
  name_native: string;
  script: string;
  is_active: boolean;
  display_order: number;
}

export interface LearnerLanguageProfile {
  learning_language: string | null;
  support_language: string | null;
  is_complete: boolean;
  // L1a: the learner's own level (CEFR for English, HSK for Chinese) and the daily new-word limit.
  declared_level?: string | null;
  daily_new_limit?: number;
}

// POST /learner/me/library/videos/{id}/lookup — meaning of any selected span (read-only).
export type LookupProvenance = "translated_from_sense" | "ai_unverified" | "dictionary_only" | "unavailable";

export interface LookupSourceView {
  name: string;
  license_name: string;
  license_url: string;
  entry_url: string;
}

export interface WordLookupView {
  segment_id: string;
  selection_start: number;
  selection_end: number;
  unit_start: number;
  unit_end: number;
  unit_text: string;
  unit_kind: "word" | "phrase";
  selection_is_part: boolean;
  headword: string | null;
  reading: string | null;
  part_of_speech: string | null;
  dictionary_gloss: string | null;
  sense_id: string | null;
  meaning: string | null;
  note: string | null;
  meaning_provenance: LookupProvenance;
  level: string | null;
  source: LookupSourceView | null;
}
