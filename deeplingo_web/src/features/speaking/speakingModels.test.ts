import { describe, expect, it } from "vitest";
import { parseJamLive, parseJamReport, parseJamSession, parseShadowingAssessment } from "./speakingModels";
import { reportPayload, sessionPayload, shadowingPayload } from "../../test/speakingFixtures";

const SEGMENT = "11111111-2222-3333-4444-555555555555";

describe("speaking decoders", () => {
  it("decodes a shadowing assessment for the requested segment only", () => {
    const parsed = parseShadowingAssessment(shadowingPayload, SEGMENT);
    expect(parsed.band).toBe("good");
    expect(parsed.words[1].error_type).toBe("mispronunciation");
    expect(() => parseShadowingAssessment(shadowingPayload, "99999999-2222-3333-4444-555555555555")).toThrow();
  });

  it("rejects out-of-range scores and unknown enums", () => {
    expect(() => parseShadowingAssessment({ ...shadowingPayload, scores: { ...shadowingPayload.scores, accuracy: 140 } }, SEGMENT)).toThrow();
    expect(() => parseShadowingAssessment({ ...shadowingPayload, band: "perfect" }, SEGMENT)).toThrow();
    expect(() =>
      parseShadowingAssessment({ ...shadowingPayload, words: [{ ...shadowingPayload.words[0], error_type: "rude" }] }, SEGMENT),
    ).toThrow();
  });

  it("decodes JAM sessions and bounds their timing", () => {
    expect(parseJamSession(sessionPayload).hints).toHaveLength(2);
    expect(() => parseJamSession({ ...sessionPayload, chunk_seconds: 60 })).toThrow();
    expect(() => parseJamSession({ ...sessionPayload, hints: [{ ...sessionPayload.hints[0], source: "server" }] })).toThrow();
  });

  it("accepts live results only for the expected chunk and known hints", () => {
    const hints = new Set(["h-prefer", "h-usually"]);
    const live = { sequence: 2, text: "I usually walk", used_hint_ids: ["h-usually"], suggested_hint_ids: [] };
    expect(parseJamLive(live, 2, hints).used_hint_ids).toEqual(["h-usually"]);
    expect(() => parseJamLive(live, 3, hints)).toThrow();
    expect(() => parseJamLive({ ...live, suggested_hint_ids: ["invented"] }, 2, hints)).toThrow();
  });

  it("decodes reports with optional feedback sections", () => {
    expect(parseJamReport(reportPayload).corrections[0].better).toBe("they turn");
    const minimal = parseJamReport({ ...reportPayload, feedback_status: "unavailable", summary: null, corrections: [], missed_opportunities: [], on_topic: null, pronunciation: null });
    expect(minimal.pronunciation).toBeNull();
    expect(() => parseJamReport({ ...reportPayload, corrections: [{ ...reportPayload.corrections[0], kind: "style" }] })).toThrow();
  });
});

describe("voice consent (Codex review 2026-11-05)", () => {
  it("tells the learner where to allow voice processing", async () => {
    const { speakingErrorMessage } = await import("./SpeakingFeedback");
    const { ApiError } = await import("../../lib/api/errors");
    expect(speakingErrorMessage(new ApiError("conflict", 409, { code: "voice_consent_required" })))
      .toBe("Allow voice processing in Profile to practise speaking.");
  });
});
