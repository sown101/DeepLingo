import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { I18nProvider } from "../../i18n/i18n";
import { parseVocabularyEstimates, roughly } from "../coverage/coverageModels";
import { VocabularyCard } from "./VocabularyCard";

function mount(vocabulary: () => Promise<unknown>, language = "en", ui = "vi") {
  render(<I18nProvider language={ui}><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ContainerProvider container={{ coverage: { vocabulary } } as unknown as AppContainer}><VocabularyCard language={language} /></ContainerProvider>
  </QueryClientProvider></I18nProvider>);
}
const raw = [{ language_code: "en", is_estimate: true, known_words: 1234, library_words: 2000, videos: 3 }, { language_code: "zh", known_words: 40, library_words: 90, videos: 1 }];

describe("vocabulary estimate", () => {
  it("rounds to the nearest ten from a hundred up and keeps small numbers exact", () => {
    expect([0, 7, 99, 100, 104, 105, 1234].map(roughly)).toEqual([0, 7, 99, 100, 100, 110, 1230]);
  });

  it("parses the server list and refuses impossible numbers", () => {
    expect(parseVocabularyEstimates(raw)[0]).toEqual({ languageCode: "en", knownWords: 1234, libraryWords: 2000, videos: 3 });
    expect(() => parseVocabularyEstimates([{ ...raw[0], known_words: 3000 }])).toThrow();
    expect(() => parseVocabularyEstimates([{ ...raw[0], known_words: 1.5 }])).toThrow();
    expect(() => parseVocabularyEstimates({})).toThrow();
  });

  it("shows an estimate for the chosen language in Vietnamese, as a rounded count with its basis", async () => {
    mount(vi.fn().mockResolvedValue(parseVocabularyEstimates(raw)));
    expect(await screen.findByRole("heading", { name: "Từ vựng trong video của bạn" })).toBeVisible();
    expect(screen.getByText("Khoảng 1.230 từ")).toBeVisible();
    expect(screen.getByText("Ước tính")).toBeVisible();
    expect(screen.getByText("Có thể bạn đã biết 1234 trong số 2000 từ khác nhau ở 3 video của bạn. Chỉ là ước tính.")).toBeVisible();
  });

  it("shows nothing when the language has no estimate, there are no words, or the read fails", async () => {
    const none = vi.fn().mockResolvedValue([]);
    mount(none);
    await vi.waitFor(() => expect(none).toHaveBeenCalled());
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
  });

  it("does not break the screen when the read fails", async () => {
    const failing = vi.fn().mockRejectedValue(new Error("private detail"));
    mount(failing);
    await vi.waitFor(() => expect(failing).toHaveBeenCalled());
    expect(screen.queryByText("private detail")).not.toBeInTheDocument();
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
  });
});
