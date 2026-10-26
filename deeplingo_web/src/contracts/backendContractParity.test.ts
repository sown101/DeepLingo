import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../lib/api/apiClient";
import { ApiError, isRetryable } from "../lib/api/errors";
import type { AuthGateway } from "../lib/auth/authGateway";
import { parseLanguages, parseLanguageProfile, parseLearnerInitializationResponse } from "../features/onboarding/onboardingApi";
import { parseLibraryVideoSummary, parseLibraryVideoDetail } from "../features/library/libraryModels";
import { parseImportResponse } from "../features/library/libraryApi";
import { parsePlayableVideo, parseVideoTranscriptView, parseConceptInteractionView } from "../features/video/videoModels";
import { parseVideoWorkspace } from "../features/video/workspace/workspaceModels";
import { parseActivityResult, parseAssessmentFeedback, parseAttemptReceipt } from "../features/shared/activities/activityModels";
import { parseVideoSessionNext, parseVideoSessionStart } from "../features/learningSession/learningSessionModels";
import { parseReviewQueuePreview, parseReviewSessionState } from "../features/review/reviewModels";
import { parseSkillStates } from "../features/progress/progressApi";
import {
  activityExecutions,
  apiErrorBodies,
  assessmentFeedback,
  attemptReceipts,
  conceptInteraction,
  conceptInteractionFromDictionary,
  ids,
  languageProfile,
  languages,
  learnerInitialization,
  libraryDetails,
  libraryDetail,
  libraryImport,
  librarySummary,
  playback,
  practiceNext,
  practiceStart,
  reviewQueue,
  reviewSessions,
  skillStates,
  transcript,
  uninitializedLanguageProfile,
  workspace,
} from "./backendV1Fixtures";

describe("current backend contract fixtures at Web decoder boundaries", () => {
  it("decodes language catalog and initialization responses without turning malformed success into defaults", () => {
    expect(parseLanguages(languages)).toHaveLength(2);
    expect(parseLanguages([{ ...languages[0], authority_note: { user_id: "not-authority" } }])[0]).not.toHaveProperty("authority_note");
    expect(() => parseLanguages([{ ...languages[0], display_order: "1" }])).toThrow(ApiError);
    expect(() => parseLanguages([{ ...languages[0], name_en: undefined }])).toThrow(ApiError);

    expect(parseLanguageProfile(languageProfile).is_complete).toBe(true);
    expect(parseLanguageProfile(uninitializedLanguageProfile)).toEqual(uninitializedLanguageProfile);
    expect(() => parseLanguageProfile({ ...languageProfile, is_complete: undefined })).toThrow(ApiError);
    expect(() => parseLanguageProfile({ ...uninitializedLanguageProfile, learning_language: undefined })).toThrow(ApiError);
    expect(() => parseLanguages([{ ...languages[0], is_active: undefined }])).toThrow(ApiError);

    expect(parseLearnerInitializationResponse(learnerInitialization)).toBeUndefined();
    expect(() => parseLearnerInitializationResponse({ ...learnerInitialization, profile_status: "unknown" })).toThrow(ApiError);
    expect(() => parseLearnerInitializationResponse({ ...learnerInitialization, existing_skill_states: undefined })).toThrow(ApiError);
  });

  it("parses every current Library status and nullable detail while rejecting drift", () => {
    for (const fixture of Object.values(libraryDetails)) {
      expect(parseLibraryVideoSummary(fixture).library_item_id).toBe(ids.libraryItem);
    }
    expect(parseLibraryVideoDetail(libraryDetail).description).toBeNull();
    expect(parseImportResponse(libraryImport).command_status).toBe("accepted");
    expect(() => parseImportResponse({ ...libraryImport, command_status: undefined })).toThrow(ApiError);
    expect(() => parseImportResponse({ ...libraryImport, item: undefined })).toThrow(ApiError);
    expect(parseLibraryVideoSummary({ ...librarySummary, user_id: "not-authority", mastery: 1 })).not.toHaveProperty("user_id");

    for (const key of ["learning_status", "learning_object_count", "thumbnail_url", "duration_ms", "failure"] as const) {
      const malformed = { ...librarySummary } as Record<string, unknown>;
      delete malformed[key];
      expect(() => parseLibraryVideoSummary(malformed)).toThrow(ApiError);
    }
    expect(() => parseLibraryVideoSummary({ ...librarySummary, learning_status: "future_status" })).toThrow(ApiError);
    expect(() => parseLibraryVideoSummary({ ...librarySummary, learning_object_count: -1 })).toThrow(ApiError);
    expect(() => parseLibraryVideoSummary({ ...librarySummary, duration_ms: undefined })).toThrow(ApiError);
    expect(() => parseLibraryVideoSummary({ ...librarySummary, failure: { code: "unknown", retryable: true, message: "x" } })).toThrow(ApiError);
    expect(() => parseLibraryVideoSummary({ ...libraryDetails.processingFailed, failure: null })).toThrow(ApiError);
    expect(() => parseLibraryVideoDetail({ ...libraryDetail, description: undefined })).toThrow(ApiError);
  });

  it("parses the workspace fixture, an empty workspace and rejects another Library item", () => {
    expect(parseVideoWorkspace(workspace, ids.libraryItem)).toEqual({
      library_item_id: ids.libraryItem, position_ms: 520000, region: workspace.region,
    });
    expect(parseVideoWorkspace({ ...workspace, position_ms: null, region: null, updated_at: null }, ids.libraryItem).region).toBeNull();
    expect(() => parseVideoWorkspace(workspace, ids.video)).toThrow(ApiError);
  });

  it("parses playback, transcript and Concept fixtures and rejects malformed success items", () => {
    expect(parsePlayableVideo(playback).external_video_id).toBe("jNQXAC9IVRw");
    expect(parsePlayableVideo({ ...playback, duration_ms: null }).duration_ms).toBeNull();
    expect(() => parsePlayableVideo({ ...playback, duration_ms: -1 })).toThrow(ApiError);

    expect(parseVideoTranscriptView(transcript).segments).toHaveLength(1);
    expect(parseVideoTranscriptView({ ...transcript, segments: [{ ...transcript.segments[0], translation: null }] }).segments[0].translation).toBeNull();
    expect(() => parseVideoTranscriptView({ ...transcript, translation_language_code: undefined })).toThrow(ApiError);
    expect(() => parseVideoTranscriptView({ ...transcript, segments: [{ ...transcript.segments[0], end_ms: 0 }] })).toThrow(ApiError);
    expect(() => parseVideoTranscriptView({ ...transcript, segments: [{ ...transcript.segments[0], learning_objects: [{ learning_object_id: ids.learningObject, start_codepoint: 0, end_codepoint: 999 }] }] })).toThrow(ApiError);
    expect(parseVideoTranscriptView({ ...transcript, forbidden_review_state: { fsrs: "ignored" } })).not.toHaveProperty("forbidden_review_state");

    expect(parseConceptInteractionView(conceptInteraction).explanation).toBeNull();
    expect(() => parseConceptInteractionView({ ...conceptInteraction, explanation: undefined })).toThrow(ApiError);
    expect(() => parseConceptInteractionView({ ...conceptInteraction, expression: undefined })).toThrow(ApiError);
    expect(() => parseConceptInteractionView({ ...conceptInteraction, explanation: "   " })).toThrow(ApiError);
    expect(() => parseConceptInteractionView({ ...conceptInteraction, end_codepoint: 500 })).toThrow(ApiError);
    expect(parseConceptInteractionView({ ...conceptInteraction, expected_answer: "ignored" })).not.toHaveProperty("expected_answer");

    expect(parseConceptInteractionView(conceptInteraction).meaning_provenance).toBe("unverified");
    const fromDictionary = parseConceptInteractionView(conceptInteractionFromDictionary);
    expect(fromDictionary.meaning_provenance).toBe("dictionary");
    expect(fromDictionary.dictionary_sense).toEqual(conceptInteractionFromDictionary.dictionary_sense);
    // An older backend that omits both fields serves unverified meanings.
    const { meaning_provenance: _p, dictionary_sense: _d, ...older } = conceptInteraction;
    expect(parseConceptInteractionView(older)).toMatchObject({ meaning_provenance: "unverified", dictionary_sense: null });
    const sense = conceptInteractionFromDictionary.dictionary_sense;
    for (const broken of [
      { ...conceptInteraction, meaning_provenance: "dictionary" },
      { ...conceptInteraction, dictionary_sense: sense },
      { ...conceptInteraction, meaning_provenance: "verified_by_ai" },
      { ...conceptInteractionFromDictionary, dictionary_sense: { ...sense, source_url: "javascript:alert(1)" } },
      { ...conceptInteractionFromDictionary, dictionary_sense: { ...sense, license_url: "http://example.test/" } },
      { ...conceptInteractionFromDictionary, dictionary_sense: { ...sense, definition: "" } },
    ]) {
      expect(() => parseConceptInteractionView(broken)).toThrow(ApiError);
    }
  });

  it("accepts only current executable activity wrappers and supported payload shapes", () => {
    for (const fixture of [
      activityExecutions.mcq,
      activityExecutions.cloze,
      activityExecutions.dictation,
      activityExecutions.translation,
      activityExecutions.sentenceBuild,
    ]) {
      expect(parseActivityResult(fixture)?.payload.kind).not.toBe("unknown");
    }
    expect(parseActivityResult(activityExecutions.unsupportedKnown)?.payload.kind).toBe("unknown");
    expect(() => parseActivityResult({
      ...activityExecutions.cloze,
      activity: { ...activityExecutions.cloze.activity, execution: { cloze_text: undefined } },
    })).toThrow(ApiError);
    expect(() => parseActivityResult({
      ...activityExecutions.dictation,
      activity: {
        ...activityExecutions.dictation.activity,
        execution: {
          ...activityExecutions.dictation.activity.execution as Record<string, unknown>,
          audio: { kind: "source_media_window", provider: "future-provider", external_video_id: "free-form", start_ms: 100, end_ms: 2100, watch_url: null },
        },
      },
    })).toThrow(ApiError);
    expect(() => parseActivityResult({ ...activityExecutions.cloze, activity: { ...activityExecutions.cloze.activity, activity_type: "future_modality" } })).toThrow(ApiError);
    expect(() => parseActivityResult({ ...activityExecutions.cloze, activity: { ...activityExecutions.cloze.activity, session_activity_id: undefined } })).toThrow(ApiError);
    expect(() => parseActivityResult({ ...activityExecutions.cloze, activity: { ...activityExecutions.cloze.activity, expected_response: "not for display" } })).not.toThrow();
  });

  it("accepts the exclude_none /next shape where null reason and learning_object_id are omitted", () => {
    const { reason: _reason, ...withoutReason } = activityExecutions.cloze;
    const { learning_object_id: _lo, ...activityWithoutLo } = activityExecutions.cloze.activity;
    const omitted = { ...withoutReason, activity: activityWithoutLo };
    const parsed = parseActivityResult(omitted);
    expect(parsed?.payload.kind).toBe("cloze");
    expect(parsed?.learningObjectId).toBeNull();
    const next = parseVideoSessionNext({ ...practiceNext.active, current_activity: omitted });
    expect(next.current_activity).not.toBeNull();
    // Present values are still validated strictly.
    expect(() => parseActivityResult({ ...activityExecutions.cloze, reason: 7 })).toThrow(ApiError);
    expect(() => parseActivityResult({ ...activityExecutions.cloze, activity: { ...activityExecutions.cloze.activity, learning_object_id: "not-a-uuid" } })).toThrow(ApiError);
  });

  it("decodes Practice lifecycle shapes and preserves server count/status authority", () => {
    expect(parseVideoSessionStart(practiceStart).status).toBe("planned");
    expect(parseVideoSessionStart({ ...practiceStart, next_session_activity_id: null, status: "completed" }).status).toBe("completed");
    expect(() => parseVideoSessionStart({ ...practiceStart, next_session_activity_id: undefined })).toThrow(ApiError);
    expect(() => parseVideoSessionStart({ ...practiceStart, activity_count: 0 })).toThrow(ApiError);

    expect(parseVideoSessionNext(practiceNext.active).status).toBe("active");
    expect(parseVideoSessionNext(practiceNext.completed).completed_count).toBe(2);
    expect(parseVideoSessionNext(practiceNext.materializationFailed).status).toBe("materialization_failed");
    expect(() => parseVideoSessionNext({ ...practiceNext.completed, completed_count: 1 })).toThrow(ApiError);
    expect(() => parseVideoSessionNext({ ...practiceNext.active, completed_count: 2 })).toThrow(ApiError);
    expect(() => parseVideoSessionNext({ ...practiceNext.active, status: "planned" })).toThrow(ApiError);
    expect(() => parseVideoSessionNext({ ...practiceNext.active, activity_count: Number.MAX_SAFE_INTEGER + 1 })).toThrow(ApiError);
    expect(() => parseVideoSessionNext({ ...practiceNext.active, completed_count: undefined })).toThrow(ApiError);
  });

  it("keeps Attempt receipts minimal across created and reconciled writes", () => {
    const created = parseAttemptReceipt(attemptReceipts.created);
    const reconciled = parseAttemptReceipt(attemptReceipts.reconciled);
    expect(created).toEqual({ attemptId: ids.attempt });
    expect(reconciled).toEqual(created);
    const attemptIdOnly = { attempt_id: attemptReceipts.created.attempt.attempt_id };
    expect(parseAttemptReceipt({ status: "submitted", attempt: attemptIdOnly, metadata: {} })).toEqual(created);
    expect(() => parseAttemptReceipt({ ...attemptReceipts.created, attempt: { ...attemptReceipts.created.attempt, attempt_id: "bad-id" } })).toThrow(ApiError);
    expect(parseAttemptReceipt({ ...attemptReceipts.created, attempt: { ...attemptReceipts.created.attempt, mastery: { score: 1 } } })).not.toHaveProperty("mastery");
  });

  it("matches current assessed and uncertain feedback serialization without inferring an outcome", () => {
    for (const fixture of Object.values(assessmentFeedback)) {
      expect(parseAssessmentFeedback(fixture).outcome).toBeDefined();
    }
    // exclude_none omits correct/score for current unassessed feedback.
    expect(parseAssessmentFeedback(assessmentFeedback.uncertain)).toMatchObject({
      status: "unassessed", outcome: "uncertain", correct: null, score: null,
    });
    // Current service can emit assessed feedback without a boolean in internal
    // feedback; its projection explicitly labels this as incorrect and does not
    // ask Web to derive correctness from score.
    expect(parseAssessmentFeedback({ status: "assessed", outcome: "incorrect", score: 1, feedback_text: "Response assessed." }).correct).toBeNull();
    expect(() => parseAssessmentFeedback({ status: "assessed", correct: true, score: 1, feedback_text: "Correct." })).toThrow(ApiError);
    expect(() => parseAssessmentFeedback({ ...assessmentFeedback.correct, outcome: "future" })).toThrow(ApiError);
    expect(() => parseAssessmentFeedback({ ...assessmentFeedback.correct, correct: false })).toThrow(ApiError);
    expect(() => parseAssessmentFeedback({ ...assessmentFeedback.partial, correct: true })).toThrow(ApiError);
    expect(() => parseAssessmentFeedback({ ...assessmentFeedback.correct, score: Number.POSITIVE_INFINITY })).toThrow(ApiError);
    expect(() => parseAssessmentFeedback({ ...assessmentFeedback.uncertain, correct: true })).toThrow(ApiError);
    expect(() => parseAssessmentFeedback({ ...assessmentFeedback.correct, feedback_text: undefined })).toThrow(ApiError);
    expect(() => parseAssessmentFeedback({ ...assessmentFeedback.correct, feedback_text: " " })).toThrow(ApiError);
  });

  it("keeps Review preview count-only and validates lifecycle count invariants", () => {
    expect(parseReviewQueuePreview(reviewQueue)).toEqual({ available_count: 3, due_count: 1, overdue_count: 1, new_count: 1 });
    expect(() => parseReviewQueuePreview({ ...reviewQueue, available_count: 4 })).toThrow(ApiError);
    expect(parseReviewQueuePreview(reviewQueue)).not.toHaveProperty("preview");

    expect(parseReviewSessionState(reviewSessions.active).status).toBe("active");
    expect(parseReviewSessionState(reviewSessions.completed).status).toBe("completed");
    expect(parseReviewSessionState(reviewSessions.nothingDue).session).toBeNull();
    expect(parseReviewSessionState(reviewSessions.materializationFailed).status).toBe("materialization_failed");
    expect(() => parseReviewSessionState({ ...reviewSessions.active, progress: { ...reviewSessions.active.progress, remaining: 3 } })).toThrow(ApiError);
    expect(() => parseReviewSessionState({ ...reviewSessions.completed, current_activity: activityExecutions.mcq })).toThrow(ApiError);
    expect(() => parseReviewSessionState({ ...reviewSessions.active, status: "future_status" })).toThrow(ApiError);
    expect(() => parseReviewSessionState({ ...reviewSessions.active, progress: { ...reviewSessions.active.progress, current_position: 4 } })).toThrow(ApiError);
    expect(() => parseReviewSessionState({ ...reviewSessions.active, progress: { ...reviewSessions.active.progress, completed: undefined } })).toThrow(ApiError);
    expect(parseReviewSessionState({ ...reviewSessions.active, concept_id: "not-consumed", review_mode: "not-consumed" })).not.toHaveProperty("concept_id");
  });

  it("validates learner skill enums, nullable timestamps and bounded finite scores", () => {
    expect(parseSkillStates(skillStates)[0].skill).toBe("listening");
    expect(parseSkillStates([{ ...skillStates[0], updated_at: null }])[0].updated_at).toBeNull();
    expect(() => parseSkillStates([{ ...skillStates[0], skill: "future_skill" }])).toThrow(ApiError);
    expect(() => parseSkillStates([{ ...skillStates[0], score: Number.NaN }])).toThrow(ApiError);
    expect(() => parseSkillStates([{ ...skillStates[0], confidence: 1.1 }])).toThrow(ApiError);
    expect(() => parseSkillStates([{ ...skillStates[0], version: undefined }])).toThrow(ApiError);
    expect(parseSkillStates([{ ...skillStates[0], fsrs: { due: "ignored" }, concept_id: "ignored" }])[0]).not.toHaveProperty("concept_id");
  });
});

describe("learner-safe API error compatibility fixtures", () => {
  it("keeps status/code/retryability distinct and never presents server details as learner copy", () => {
    const cases = [
      [401, apiErrorBodies.unauthorized401, "unauthorized", false],
      [400, apiErrorBodies.validation400, "validation", false],
      [404, apiErrorBodies.notFound404, "not_found", false],
      [409, apiErrorBodies.submissionConflict409, "conflict", false],
      [422, apiErrorBodies.validation422, "validation", false],
      [503, apiErrorBodies.attemptUnavailable503, "server", true],
      [503, apiErrorBodies.practiceUnavailable503, "server", true],
      [500, apiErrorBodies.internal500, "server", true],
    ] as const;
    for (const [status, body, kind, retryable] of cases) {
      const responseBody = body.detail;
      const error = new ApiError(
        status === 401 ? "unauthorized" : status === 404 ? "not_found" : status === 409 ? "conflict" : status === 400 || status === 422 ? "validation" : "server",
        status,
        typeof responseBody === "string"
          ? { message: responseBody, raw: body }
          : { code: responseBody.code, message: responseBody.message, raw: body },
      );
      expect(error.kind).toBe(kind);
      expect(isRetryable(error)).toBe(retryable);
      expect(error.message).not.toContain(typeof responseBody === "string" ? responseBody : responseBody.message ?? "");
    }
    const conflict = new ApiError("conflict", 409, { message: "submission_conflict", raw: apiErrorBodies.submissionConflict409 });
    expect(conflict.detail.message).toBe("submission_conflict");
    expect(conflict.message).not.toContain("private internal diagnostic");
    const server = new ApiError("server", 500, { message: "private internal diagnostic — must not be rendered", raw: apiErrorBodies.internal500 });
    expect(server.detail.raw).toEqual(apiErrorBodies.internal500);
    expect(server.message).toBe("The service is temporarily unavailable.");
    // Feature screens render fixed scope-specific copy; transport diagnostics
    // are retained for classification only and are never the UI state here.
    const learnerCopy = "Practice could not start. Please retry.";
    expect(learnerCopy).not.toContain(server.detail.message ?? "");
  });

  it("keeps network, timeout, malformed success and HTTP server errors distinct", async () => {
    const gateway: AuthGateway = {
      getClient: () => { throw new Error("unused"); },
      currentSession: vi.fn(async () => ({ userId: "user", accessToken: "token" })),
      onAuthStateChange: () => () => {},
      signUp: async () => ({ needsConfirmation: false }),
      signIn: async () => {},
      signOut: async () => {},
      resetPassword: async () => {},
      updatePassword: async () => {},
    };
    vi.stubGlobal("fetch", vi.fn(async () => new Response("not-json", { status: 200 })));
    const client = new ApiClient({ baseUrl: "/api/v1/v3", authGateway: gateway });
    await expect(client.get("/learner/me/skills")).rejects.toMatchObject({ kind: "parse", status: 200 });
    vi.unstubAllGlobals();

    const httpCases = [
      [401, apiErrorBodies.unauthorized401, "unauthorized", false],
      [400, apiErrorBodies.validation400, "validation", false],
      [404, apiErrorBodies.notFound404, "not_found", false],
      [409, apiErrorBodies.submissionConflict409, "conflict", false],
      [422, apiErrorBodies.validation422, "validation", false],
      [503, apiErrorBodies.attemptUnavailable503, "server", true],
      [503, apiErrorBodies.practiceUnavailable503, "server", true],
      [500, apiErrorBodies.internal500, "server", true],
    ] as const;
    for (const [status, body, kind, retryable] of httpCases) {
      vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));
      let caught: unknown;
      try {
        await client.get("/learner/me/skills");
      } catch (error) {
        caught = error;
      }
      expect(caught).toBeInstanceOf(ApiError);
      const error = caught as ApiError;
      expect(error.kind).toBe(kind);
      expect(isRetryable(error)).toBe(retryable);
      expect(error.message).not.toContain("private internal diagnostic");
      if (status === 409) expect(error.detail.message).toBe("submission_conflict");
      vi.unstubAllGlobals();
    }

    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("offline"); }));
    await expect(client.get("/learner/me/skills")).rejects.toMatchObject({ kind: "network", status: null });
    vi.unstubAllGlobals();

    vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => new Promise<Response>((_resolve, reject) => {
      init.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
    })));
    await expect(client.get("/learner/me/skills", { timeoutMs: 1 })).rejects.toMatchObject({ kind: "timeout", status: null });
    vi.unstubAllGlobals();
  });
});
