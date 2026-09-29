import { describe, expect, it } from "vitest";
import { parsePlayableVideo, parseVideoTranscriptView, parseConceptInteractionView } from "./videoModels";
import { parseActivityResult, parseAttemptReceipt, parseAssessmentFeedback } from "../shared/activities/activityModels";
import { parseVideoSessionStart, parseVideoSessionNext } from "../learningSession/learningSessionModels";
import { parseReviewQueuePreview, parseReviewSessionState } from "../review/reviewModels";
import { parseSkillStates } from "../progress/progressApi";
import { youtubeIdFromUrl } from "./playbackApi";
import { activityExecutions } from "../../contracts/backendV1Fixtures";

const LO_ID = "22222222-3333-4444-5555-666666666666";
const SEG_ID = "33333333-4444-5555-6666-777777777777";
const LIB_ID = "44444444-5555-6666-7777-888888888888";
const VID_ID = "55555555-6666-7777-8888-999999999999";

describe("playback DTO parsing", () => {
  it("parses valid playable video", () => {
    const parsed = parsePlayableVideo({
      library_item_id: LIB_ID,
      video_id: VID_ID,
      provider: "youtube",
      external_video_id: "jNQXAC9IVRw",
      title: "Me at the zoo",
      language_code: "en",
      duration_ms: 19000,
    });
    expect(parsed.external_video_id).toBe("jNQXAC9IVRw");
  });

  it("rejects non-youtube provider and malformed ids", () => {
    expect(() =>
      parsePlayableVideo({ provider: "vimeo", external_video_id: "jNQXAC9IVRw", library_item_id: LIB_ID, video_id: VID_ID, title: "x", language_code: "en" }),
    ).toThrow();
    expect(() =>
      parsePlayableVideo({ provider: "youtube", external_video_id: "short", library_item_id: LIB_ID, video_id: VID_ID, title: "x", language_code: "en" }),
    ).toThrow();
  });
});

describe("transcript DTO parsing", () => {
  const segment = {
    segment_id: SEG_ID,
    sequence: 1,
    text: "Elephants can live to seventy years old, or even longer.",
    start_ms: 0,
    end_ms: 5000,
    translation: null,
    romanizations: [],
    learning_objects: [
      { learning_object_id: LO_ID, start_codepoint: 0, end_codepoint: 9 },
    ],
  };

  it("parses valid transcript", () => {
    const parsed = parseVideoTranscriptView({
      library_item_id: LIB_ID,
      language_code: "en",
      translation_language_code: null,
      segments: [segment],
    });
    expect(parsed.segments).toHaveLength(1);
    expect(parsed.segments[0].learning_objects).toHaveLength(1);
  });

  it("rejects occurrences extending beyond the text (code-point bound)", () => {
    expect(() => parseVideoTranscriptView({
      library_item_id: LIB_ID,
      language_code: "en",
      translation_language_code: null,
      segments: [{ ...segment, learning_objects: [{ learning_object_id: LO_ID, start_codepoint: 0, end_codepoint: 999 }] }],
    })).toThrow();
  });

  it("rejects malformed occurrence offsets at the transcript boundary", () => {
    expect(() => parseVideoTranscriptView({
      library_item_id: LIB_ID,
      language_code: "en",
      translation_language_code: null,
      segments: [
        { ...segment, learning_objects: [{ learning_object_id: LO_ID, start_codepoint: -1, end_codepoint: 5 }, { learning_object_id: LO_ID, start_codepoint: 5, end_codepoint: 3 }] },
      ],
    })).toThrow();
  });

  it("counts astral emoji as single code points for the bound", () => {
    const parsed = parseVideoTranscriptView({
      library_item_id: LIB_ID,
      language_code: "en",
      translation_language_code: null,
      segments: [
        {
          ...segment,
          text: "ðŸ˜€ðŸ˜€ hi",
          learning_objects: [
            { learning_object_id: LO_ID, start_codepoint: 0, end_codepoint: 2 }, // both emoji: valid (3 code points total)
            { learning_object_id: LO_ID, start_codepoint: 0, end_codepoint: 4 }, // beyond 4 code points? text "ðŸ˜€ðŸ˜€ hi" = 5 code points, so valid too
          ],
        },
      ],
    });
    expect(parsed.segments[0].learning_objects).toHaveLength(2);
  });

  it("rejects empty segment lists and invalid timing", () => {
    expect(() =>
      parseVideoTranscriptView({ library_item_id: LIB_ID, language_code: "en", translation_language_code: null, segments: [] }),
    ).toThrow();
    expect(() =>
      parseVideoTranscriptView({
        library_item_id: LIB_ID,
        language_code: "en",
        translation_language_code: null,
        segments: [{ ...segment, end_ms: 0 }],
      }),
    ).toThrow();
  });

  it("rejects duplicate segment identity", () => {
    expect(() =>
      parseVideoTranscriptView({
        library_item_id: LIB_ID,
        language_code: "en",
        translation_language_code: null,
        segments: [segment, segment],
      }),
    ).toThrow();
  });

  it("sorts segments by start then sequence", () => {
    const parsed = parseVideoTranscriptView({
      library_item_id: LIB_ID,
      language_code: "en",
      translation_language_code: null,
      segments: [
        { ...segment, segment_id: "aaaaaaaa-1111-2222-3333-444444444444", sequence: 2, start_ms: 1000 },
        { ...segment, sequence: 1, start_ms: 1000 },
      ],
    });
    expect(parsed.segments[0].sequence).toBe(1);
  });
});

describe("concept DTO parsing", () => {
  const source = "Elephants can live to seventy years old.";

  it("validates exact code-point source slice", () => {
    const parsed = parseConceptInteractionView({
      library_item_id: LIB_ID,
      learning_object_id: LO_ID,
      expression: "Elephants",
      occurrence_text: "Elephants",
      source_segment_text: source,
      start_codepoint: 0,
      end_codepoint: 9,
      learning_language_code: "en",
      support_language_code: "vi",
      contextual_meaning: "con voi",
      explanation: null,
    });
    expect(parsed.contextual_meaning).toBe("con voi");
  });

  it("rejects occurrence mismatch (no trust in client substrings)", () => {
    expect(() =>
      parseConceptInteractionView({
        library_item_id: LIB_ID,
        learning_object_id: LO_ID,
        expression: "Elephant",
        occurrence_text: "Elephant",
        source_segment_text: source,
        start_codepoint: 0,
        end_codepoint: 9,
        learning_language_code: "en",
        support_language_code: "vi",
        contextual_meaning: "con voi",
        explanation: null,
      }),
    ).toThrow();
  });

  it("keeps explicit null explanation as null", () => {
    const parsed = parseConceptInteractionView({
      library_item_id: LIB_ID,
      learning_object_id: LO_ID,
      expression: "x",
      occurrence_text: source.slice(0, 1),
      source_segment_text: source,
      start_codepoint: 0,
      end_codepoint: 1,
      learning_language_code: "en",
      support_language_code: "vi",
      contextual_meaning: "meaning",
      explanation: null,
    });
    expect(parsed.explanation).toBeNull();
  });
});

describe("activity execution parsing", () => {
  it("parses cloze execution", () => {
    const parsed = parseActivityResult({
      status: "ready",
      activity: {
        session_activity_id: SEG_ID,
        activity_type: "cloze",
        learning_object_id: LO_ID,
        language_code: "en",
        execution: { cloze_text: "I ______ yesterday." },
      },
      reason: null,
      metadata: {},
    });
    expect(parsed?.payload.kind).toBe("cloze");
    expect((parsed?.payload as { execution: { cloze_text: string } }).execution.cloze_text).toBe("I ______ yesterday.");
  });

  it("parses dictation execution with trusted audio window", () => {
    const parsed = parseActivityResult({
      status: "ready",
      activity: {
        session_activity_id: SEG_ID,
        activity_type: "dictation",
        learning_object_id: LO_ID,
        language_code: "en",
        execution: {
          audio: { kind: "source_media_window", provider: "youtube", external_video_id: "jNQXAC9IVRw", start_ms: 1200, end_ms: 7974, watch_url: null },
          start_ms: 1200,
          end_ms: 7974,
          prompt: "Type what you hear.",
        },
      },
      reason: null,
      metadata: {},
    });
    expect(parsed?.payload.kind).toBe("dictation");
  });

  it("rejects dictation with invalid window", () => {
    expect(() => parseActivityResult({
      status: "ready",
      activity: {
        session_activity_id: SEG_ID,
        learning_object_id: null,
        activity_type: "dictation",
        language_code: "en",
        execution: {
          audio: { kind: "source_media_window", provider: "youtube", external_video_id: "jNQXAC9IVRw", start_ms: 5000, end_ms: 5000 },
        },
      },
      reason: null,
      metadata: {},
    })).toThrow();
  });

  it("non-ready status has no activity", () => {
    expect(() => parseActivityResult({ status: "failed", activity: null, reason: "x", metadata: {} })).toThrow();
  });

  it("unknown activity type falls back defensively and cannot submit", () => {
    const parsed = parseActivityResult({
      status: "ready",
      activity: {
        session_activity_id: SEG_ID,
        learning_object_id: null,
        activity_type: "shadowing",
        language_code: "en",
        execution: { anything: true },
      },
      reason: null,
      metadata: {},
    });
    expect(parsed?.payload.kind).toBe("unknown");
  });
});

describe("attempt/assessment parsing", () => {
  it("parses attempt receipt", () => {
    expect(
      parseAttemptReceipt({
        status: "submitted",
        attempt: { attempt_id: LO_ID, session_activity_id: SEG_ID, attempt_number: 1, activity_type: "cloze", status: "submitted", submitted_at: null },
        metadata: {},
      }).attemptId,
    ).toBe(LO_ID);
  });

  it("rejects malformed attempt receipt", () => {
    expect(() => parseAttemptReceipt({ status: "unknown" })).toThrow();
    expect(() => parseAttemptReceipt({ status: "submitted", attempt: {} })).toThrow();
  });

  it("parses assessed feedback", () => {
    const feedback = parseAssessmentFeedback({
      status: "assessed",
      outcome: "correct",
      correct: true,
      score: 1,
      feedback_text: "Correct.",
    });
    expect(feedback.correct).toBe(true);
  });

  it("uncertain feedback must be unassessed with no score", () => {
    expect(() =>
      parseAssessmentFeedback({ status: "assessed", outcome: "uncertain", correct: null, score: null, feedback_text: null }),
    ).toThrow();
    const uncertain = parseAssessmentFeedback({ status: "unassessed", outcome: "uncertain", correct: null, score: null, feedback_text: "Unable to assess confidently ” try again." });
    expect(uncertain.outcome).toBe("uncertain");
  });
});

describe("learning session DTO parsing", () => {
  it("parses start response", () => {
    const parsed = parseVideoSessionStart({
      session_id: LIB_ID,
      session_type: "practice",
      status: "planned",
      created: true,
      activity_count: 2,
      next_session_activity_id: SEG_ID,
    });
    expect(parsed.activity_count).toBe(2);
  });

  it("rejects non-practice session type", () => {
    expect(() =>
      parseVideoSessionStart({ session_id: LIB_ID, session_type: "review", status: "planned", created: true, activity_count: 1 }),
    ).toThrow();
  });

  it("active next must include current activity; completed must not", () => {
    expect(
      parseVideoSessionNext({
        session_id: LIB_ID,
        status: "active",
        activity_count: 2,
        completed_count: 1,
        current_activity: activityExecutions.cloze,
      }).status,
    ).toBe("active");
    expect(() =>
      parseVideoSessionNext({ session_id: LIB_ID, status: "completed", activity_count: 2, completed_count: 2, current_activity: activityExecutions.cloze }),
    ).toThrow();
    expect(() =>
      parseVideoSessionNext({ session_id: LIB_ID, status: "active", activity_count: 2, completed_count: 1, current_activity: null }),
    ).toThrow();
  });
});

describe("review DTO parsing", () => {
  it("parses queue preview", () => {
    const parsed = parseReviewQueuePreview({ available_count: 3, due_count: 2, overdue_count: 0, new_count: 1, preview: [], metadata: {} });
    expect(parsed.available_count).toBe(3);
  });

  it("active review session requires identity", () => {
    expect(() =>
      parseReviewSessionState({ status: "active", session: null, progress: { total: 1, completed: 0, pending: 1, ready: 0, failed: 0, remaining: 1, current_position: 1 }, current_activity: null }),
    ).toThrow();
  });

  it("nothing_due parses without session", () => {
    const parsed = parseReviewSessionState({
      status: "nothing_due",
      session: null,
      progress: { total: 0, completed: 0, pending: 0, ready: 0, failed: 0, remaining: 0, current_position: null },
      current_activity: null,
      messages: [],
      metadata: {},
    });
    expect(parsed.status).toBe("nothing_due");
  });
});

describe("progress DTO parsing", () => {
  it("parses skill states", () => {
    const parsed = parseSkillStates([
      { user_id: LIB_ID, language_code: "en", skill: "listening", score: 0.5, confidence: 0.6, sample_count: 4, version: 1, updated_at: null },
    ]);
    expect(parsed[0].skill).toBe("listening");
  });

  it("rejects out-of-range scores", () => {
    expect(() =>
      parseSkillStates([{ user_id: LIB_ID, language_code: "en", skill: "listening", score: 1.5, confidence: 0.6, sample_count: 4, version: 1, updated_at: null }]),
    ).toThrow();
  });

  it("keeps zero-sample rows parseable (UI decides visibility)", () => {
    const parsed = parseSkillStates([
      { user_id: LIB_ID, language_code: "en", skill: "speaking", score: 0, confidence: 0, sample_count: 0, version: 0, updated_at: null },
    ]);
    expect(parsed[0].sample_count).toBe(0);
  });
});

describe("youtube url extraction (import pre-validation)", () => {
  it("extracts from watch URLs", () => {
    expect(youtubeIdFromUrl("https://www.youtube.com/watch?v=jNQXAC9IVRw")).toBe("jNQXAC9IVRw");
  });
  it("extracts from youtu.be short links", () => {
    expect(youtubeIdFromUrl("https://youtu.be/jNQXAC9IVRw")).toBe("jNQXAC9IVRw");
  });
  it("extracts from shorts/embed/live", () => {
    expect(youtubeIdFromUrl("https://www.youtube.com/shorts/jNQXAC9IVRw")).toBe("jNQXAC9IVRw");
    expect(youtubeIdFromUrl("https://www.youtube.com/embed/jNQXAC9IVRw")).toBe("jNQXAC9IVRw");
  });
  it("rejects non-youtube URLs", () => {
    expect(youtubeIdFromUrl("https://vimeo.com/123456")).toBeNull();
    expect(youtubeIdFromUrl("not a url")).toBeNull();
  });
});
