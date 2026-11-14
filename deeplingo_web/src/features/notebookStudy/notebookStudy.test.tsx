import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ContainerProvider, type AppContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { startPcmRecorder } from "../../lib/audio/pcmRecorder";
import { PronounceDialog } from "./PronounceDialog";
import { ReviewSetupSheet } from "./ReviewSetupSheet";
import type { StudyWord } from "./studyTypes";

vi.mock("../../lib/audio/pcmRecorder", async (original) => ({
  ...(await original<typeof import("../../lib/audio/pcmRecorder")>()),
  startPcmRecorder: vi.fn(),
}));

const word = (id: string, text: string, gloss: string | null, extra: Partial<StudyWord> = {}): StudyWord => ({
  conceptId: id, languageCode: "en", text, traditional: null, reading: null, gloss, note: null, favorite: false, ...extra,
});

function fakes() {
  return {
    notebook: {
      assessPronunciation: vi.fn(async () => ({ text: "airport", band: "good", pronunciation: 82, accuracy: 80, fluency: 80 })),
      audioUrl: vi.fn(async () => "blob:audio"),
    },
  };
}
type Fakes = ReturnType<typeof fakes>;

function Where() {
  const location = useLocation();
  return <output data-testid="where">{location.pathname + location.search}</output>;
}

function mount(container: Fakes, ui: React.ReactNode, entry: string, path: string) {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ContainerProvider container={container as unknown as AppContainer}>
          <Routes><Route path={path} element={ui} /><Route path="*" element={<Where />} /></Routes>
        </ContainerProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

describe("review setup", () => {
  const list = [word("a", "airport", "san bay"), word("b", "bridge", "cay cau"), word("c", "cloud", "dam may")];

  it("starts the one review session with the chosen words, the chosen way to practise and the way back", async () => {
    mount(fakes(), <ReviewSetupSheet scope="nb1" words={list} preselected={["a", "c"]} onClose={() => undefined} />, "/s", "/s");
    await userEvent.click(screen.getByRole("radio", { name: "Writing" }));
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(screen.getByTestId("where").textContent).toBe("/review/en?mode=writing&concepts=a%2Cc&back=%2Fwords%2Flists%2Fnb1");
  });

  it("practises mixed by default and cannot start with no words", async () => {
    mount(fakes(), <ReviewSetupSheet scope="all" words={list} preselected={[]} onClose={() => undefined} />, "/s", "/s");
    expect(screen.getByRole("radio", { name: "Mixed" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "bridge" }));
    await userEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(screen.getByTestId("where").textContent).toBe("/review/en?mode=mixed&concepts=b&back=%2Fwords");
  });
});

describe("pronunciation", () => {
  const list = [word("a", "airport", "san bay"), word("b", "bridge", "cay cau")];
  const recorder = (seconds = 1) => ({ takeChunk: vi.fn(), stop: vi.fn(() => new Int16Array(16_000 * seconds)), dispose: vi.fn() });

  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => "blob:attempt");
    URL.revokeObjectURL = vi.fn();
  });

  it("stops the microphone when the dialog closes", async () => {
    const mic = recorder();
    vi.mocked(startPcmRecorder).mockResolvedValue(mic);
    const onClose = vi.fn();
    mount(fakes(), <PronounceDialog words={list} onClose={onClose} />, "/p", "/p");
    await userEvent.click(screen.getByRole("button", { name: "Start recording" }));
    await screen.findByRole("button", { name: "Stop recording" });
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(mic.dispose).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });

  it("stops the microphone on unmount and when Escape closes it", async () => {
    const mic = recorder();
    vi.mocked(startPcmRecorder).mockResolvedValue(mic);
    const onClose = vi.fn();
    const view = mount(fakes(), <PronounceDialog words={list} onClose={onClose} />, "/p", "/p");
    await userEvent.click(screen.getByRole("button", { name: "Start recording" }));
    await screen.findByRole("button", { name: "Stop recording" });
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalled();
    expect(mic.dispose).toHaveBeenCalledTimes(1);
    view.unmount();
    expect(mic.dispose.mock.calls.length).toBeGreaterThanOrEqual(1);
  });

  it("scores the attempt with the word's language and offers replay", async () => {
    vi.mocked(startPcmRecorder).mockResolvedValue(recorder());
    const api = fakes();
    mount(api, <PronounceDialog words={list} initialIndex={1} onClose={() => undefined} />, "/p", "/p");
    await userEvent.click(screen.getByRole("button", { name: "Start recording" }));
    await userEvent.click(await screen.findByRole("button", { name: "Stop recording" }));
    expect(await screen.findByText(/Pronunciation score: 82/)).toBeInTheDocument();
    expect(screen.getByText(/Good job/)).toBeInTheDocument();
    expect(api.notebook.assessPronunciation).toHaveBeenCalledWith("en", "bridge", expect.any(Blob));
    expect(screen.getByRole("button", { name: "Replay your attempt" })).toBeEnabled();
  });

  it("explains a missing voice consent", async () => {
    vi.mocked(startPcmRecorder).mockResolvedValue(recorder());
    const api = fakes();
    api.notebook.assessPronunciation.mockRejectedValueOnce(new ApiError("conflict", 409, { code: "voice_consent_required" }));
    mount(api, <PronounceDialog words={list} onClose={() => undefined} />, "/p", "/p");
    await userEvent.click(screen.getByRole("button", { name: "Start recording" }));
    await userEvent.click(await screen.findByRole("button", { name: "Stop recording" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Allow voice processing");
  });
});
