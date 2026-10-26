import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DictationRenderer, McqRenderer } from "./ActivityRenderers";
import type { ParsedActivity } from "./activityModels";

const LO_ID = "55555555-6666-7777-8888-999999999999";

function dictationActivity(): ParsedActivity {
  return {
    sessionActivityId: "act-1",
    activityType: "dictation",
    languageCode: "en",
    learningObjectId: LO_ID,
    payload: {
      kind: "dictation",
      execution: {
        audio: {
          kind: "source_media_window",
          provider: "youtube",
          external_video_id: "jNQXAC9IVRw",
          start_ms: 1200,
          end_ms: 7974,
          watch_url: null,
        },
        start_ms: 1200,
        end_ms: 7974,
        prompt: "Type what you hear.",
      },
    },
  };
}

function mcqActivity(): ParsedActivity {
  return {
    sessionActivityId: "act-2",
    activityType: "mcq",
    languageCode: "en",
    learningObjectId: null,
    payload: {
      kind: "mcq",
      execution: { question: "Pick one", options: ["a", "b", "c", "d"] },
    },
  };
}

describe("DictationRenderer hooks safety", () => {
  it("renders null for a non-dictation payload without crashing", () => {
    const { container } = render(
      <DictationRenderer activity={mcqActivity()} busy={false} onSubmit={vi.fn()} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("keeps hook order stable when the payload kind changes between renders", () => {
    // Before the W07 fix this produced a React hook-order error: useEffect
    // ran conditionally after the payload-kind early return.
    const { rerender, container } = render(
      <DictationRenderer activity={dictationActivity()} busy={false} onSubmit={vi.fn()} />,
    );
    expect(screen.getByText("Type what you hear.")).toBeInTheDocument();
    rerender(<DictationRenderer activity={mcqActivity()} busy={false} onSubmit={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<DictationRenderer activity={dictationActivity()} busy={false} onSubmit={vi.fn()} />);
    expect(screen.getByText("Type what you hear.")).toBeInTheDocument();
  });

  it("renders the trusted audio iframe and pauses it on unmount", () => {
    const posted: Array<{ message: string; target: string }> = [];
    const postMessage = vi.fn((message: string, target: string) => {
      posted.push({ message, target });
    });
    const { unmount } = render(
      <DictationRenderer activity={dictationActivity()} busy={false} onSubmit={vi.fn()} />,
    );
    const frame = document.querySelector(".dictation-audio iframe") as HTMLIFrameElement;
    expect(frame).not.toBeNull();
    // Simulate the mounted content window for the cleanup path.
    Object.defineProperty(frame, "contentWindow", {
      configurable: true,
      value: { postMessage },
    });
    unmount();
    const pause = posted.find((p) => p.message.includes('"pauseVideo"'));
    expect(pause).toBeDefined();
  });

  it("plays the clip through the trusted origin and stops at the clip end", () => {
    const posted: Array<{ message: string; target: string }> = [];
    const contentWindow = { postMessage: vi.fn((message: string, target: string) => posted.push({ message, target })) };
    render(<DictationRenderer activity={dictationActivity()} busy={false} onSubmit={vi.fn()} />);
    const frame = document.querySelector(".dictation-audio iframe") as HTMLIFrameElement;
    Object.defineProperty(frame, "contentWindow", { configurable: true, value: contentWindow });
    fireEvent.load(frame);
    expect(posted[0].message).toContain('"listening"');
    // The learner's click may start this cross-origin player only with `autoplay` delegated.
    expect(frame.getAttribute("allow")).toContain("autoplay");

    const send = (event: string, info: unknown) => {
      const message = new MessageEvent("message", {
        data: JSON.stringify({ event, info }),
        origin: "https://www.youtube-nocookie.com",
      });
      Object.defineProperty(message, "source", { value: contentWindow });
      act(() => {
        window.dispatchEvent(message);
      });
    };
    const deliver = (info: unknown) => send("infoDelivery", info);

    // Pressed before the player is ready: nothing is sent until onReady arrives.
    fireEvent.click(screen.getByRole("button", { name: "Play" }));
    expect(screen.getByRole("button", { name: "Playing…" })).toBeDisabled();
    expect(posted.some((p) => p.message.includes('"seekTo"'))).toBe(false);
    send("onReady", null);
    expect(posted.some((p) => p.message.includes('"seekTo"') && p.message.includes("1.2"))).toBe(true);
    expect(posted.some((p) => p.message.includes('"playVideo"'))).toBe(true);
    expect(posted.every((p) => p.target === "https://www.youtube-nocookie.com")).toBe(true);

    deliver({ playerState: 1 });
    deliver({ currentTime: 5 });
    expect(posted.some((p) => p.message.includes('"pauseVideo"'))).toBe(false);
    deliver({ currentTime: 8 });
    expect(posted.some((p) => p.message.includes('"pauseVideo"'))).toBe(true);
    expect(screen.getByRole("button", { name: "Play again" })).toBeEnabled();
  });

  it("re-enables Play when the player never starts", () => {
    vi.useFakeTimers();
    try {
      render(<DictationRenderer activity={dictationActivity()} busy={false} onSubmit={vi.fn()} />);
      fireEvent.click(screen.getByRole("button", { name: "Play" }));
      expect(screen.getByRole("button", { name: "Playing…" })).toBeDisabled();
      act(() => {
        vi.advanceTimersByTime(4000);
      });
      expect(screen.getByRole("button", { name: "Play again" })).toBeEnabled();
    } finally {
      vi.useRealTimers();
    }
  });

  it("renders an mcq activity through the shared renderer", () => {
    render(<McqRenderer activity={mcqActivity()} busy={false} onSubmit={vi.fn()} />);
    expect(screen.getByText("Pick one")).toBeInTheDocument();
    expect(screen.getAllByRole("radio")).toHaveLength(4);
    fireEvent.click(screen.getAllByRole("radio")[0]);
    expect(screen.getAllByRole("radio")[0]).toHaveAttribute("aria-checked", "true");
  });
});
