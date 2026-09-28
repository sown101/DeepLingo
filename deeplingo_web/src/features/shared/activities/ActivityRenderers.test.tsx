import { fireEvent, render, screen } from "@testing-library/react";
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

  it("renders an mcq activity through the shared renderer", () => {
    render(<McqRenderer activity={mcqActivity()} busy={false} onSubmit={vi.fn()} />);
    expect(screen.getByText("Pick one")).toBeInTheDocument();
    expect(screen.getAllByRole("radio")).toHaveLength(4);
    fireEvent.click(screen.getAllByRole("radio")[0]);
    expect(screen.getAllByRole("radio")[0]).toHaveAttribute("aria-checked", "true");
  });
});
