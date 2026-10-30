import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ReadAloud } from "./ReadAloud";

class FakeUtterance {
  onend: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(public text: string) {}
  lang = "";
}

describe("Home greeting read aloud (FR-4.2)", () => {
  const speak = vi.fn();
  const cancel = vi.fn();

  beforeEach(() => {
    speak.mockReset();
    cancel.mockReset();
    vi.stubGlobal("SpeechSynthesisUtterance", FakeUtterance);
    Object.defineProperty(window, "speechSynthesis", { configurable: true, value: { speak, cancel } });
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    Reflect.deleteProperty(window, "speechSynthesis");
  });

  it("speaks the greeting only when pressed, in the greeting's language, and stops on a second press", async () => {
    render(<ReadAloud text="Chào bạn!" lang="vi" />);
    expect(speak).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Listen to the greeting" }));
    expect(speak).toHaveBeenCalledTimes(1);
    const utterance = speak.mock.calls[0][0] as FakeUtterance;
    expect(utterance.text).toBe("Chào bạn!");
    expect(utterance.lang).toBe("vi");
    await userEvent.click(screen.getByRole("button", { name: "Stop listening" }));
    expect(speak).toHaveBeenCalledTimes(1);
    expect(cancel).toHaveBeenCalled();
  });

  it("goes back to the listen button when the speech ends", async () => {
    render(<ReadAloud text="Hello" lang="en" />);
    await userEvent.click(screen.getByRole("button", { name: "Listen to the greeting" }));
    act(() => (speak.mock.calls[0][0] as FakeUtterance).onend?.());
    expect(screen.getByRole("button", { name: "Listen to the greeting" })).toBeInTheDocument();
  });

  it("stops reading when the learner leaves the screen", async () => {
    const view = render(<ReadAloud text="Hello" lang="en" />);
    await userEvent.click(screen.getByRole("button", { name: "Listen to the greeting" }));
    cancel.mockClear();
    view.unmount();
    expect(cancel).toHaveBeenCalled();
  });

  it("shows no button when the device has no speech synthesis", () => {
    Reflect.deleteProperty(window, "speechSynthesis");
    render(<ReadAloud text="Hello" lang="en" />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
