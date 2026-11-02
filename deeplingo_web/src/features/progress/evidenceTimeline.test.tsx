import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { I18nProvider } from "../../i18n/i18n";
import type { MyWord } from "../words/wordsModels";
import { EvidenceTimeline, evidenceFor } from "./EvidenceTimeline";
import type { SpeakingHistoryItem } from "./learningProgressModels";

const word = (conceptId: string, text: string, rung: number, addedAt: string | null, saved = true): MyWord => ({
  conceptId, languageCode: "en", text, kind: "word", gloss: null, list: "saved", saved, saveSource: "manual", addedAt,
  nextReviewAt: null, status: "active", explicit: true, priority: 0, levelLabel: null, rung, aboveLevel: false,
});
const session = (sessionId: string, occurredAt: string, events: SpeakingHistoryItem["events"]): SpeakingHistoryItem => ({
  sessionId, languageCode: "en", libraryItemId: null, occurredAt, status: "completed", targets: [], events,
});

describe("evidence timeline", () => {
  const words = [word("a", "itinerary", 4, "2026-10-12T10:00:00Z"), word("b", "book a room", 3, "2026-10-14T10:00:00Z"),
    word("c", "airport", 0, "2026-10-20T10:00:00Z"), word("d", "unsaved", 5, null, false)];
  const sessions = [
    session("s2", "2026-10-28T10:00:00Z", [{ conceptId: "a", text: "itinerary", kind: "spontaneous_use" }]),
    session("s1", "2026-10-15T10:00:00Z", [{ conceptId: "a", text: "itinerary", kind: "framed_use" }]),
  ];

  it("takes the earliest session for each step and ignores words that are not saved", () => {
    const result = evidenceFor(words, sessions);
    expect(result.map(item => item.word.text)).toEqual(["itinerary", "book a room", "airport"]);
    expect(result[0].steps.map(step => [step.done, step.at])).toEqual([[true, "2026-10-12T10:00:00Z"], [true, "2026-10-15T10:00:00Z"], [true, "2026-10-28T10:00:00Z"]]);
    // No session is loaded for this word, so the rung still says it was spoken, but not on your own.
    expect(result[1].steps.map(step => [step.done, step.at])).toEqual([[true, "2026-10-14T10:00:00Z"], [true, null], [false, null]]);
    expect(result[2].steps.map(step => step.done)).toEqual([true, false, false]);
  });

  it("shows at most five words and an empty note without any", async () => {
    const many = Array.from({ length: 8 }, (_, index) => word(`w${index}`, `w${index}`, 0, "2026-10-01T10:00:00Z"));
    expect(evidenceFor(many, [])).toHaveLength(5);
    render(<I18nProvider language="vi"><EvidenceTimeline words={[]} sessions={[]} /></I18nProvider>);
    expect(await screen.findByRole("heading", { name: "Bằng chứng" })).toBeInTheDocument();
    expect(screen.getByText("Chưa có bằng chứng. Lưu một từ và nói với Tata để bắt đầu.")).toBeInTheDocument();
  });

  it("names each step in Vietnamese and says Chưa for one not reached", async () => {
    render(<I18nProvider language="vi"><EvidenceTimeline words={words} sessions={sessions} /></I18nProvider>);
    const airport = await screen.findByRole("region", { name: "airport" });
    await within(airport).findByText("Đã lưu");
    expect(within(airport).getByText("Đã lưu")).toBeInTheDocument();
    expect(within(airport).getByText("Lần đầu nói")).toBeInTheDocument();
    expect(within(airport).getByText("Dùng độc lập")).toBeInTheDocument();
    expect(within(airport).getAllByText("Chưa")).toHaveLength(2);
  });
});
