import { describe, expect, it, vi } from "vitest";
import {
  YOUTUBE_EMBED_ORIGIN,
  isTrustedPlayerMessage,
  postPlayerCommand,
  youTubeEmbedSrc,
} from "./media";

function messageEvent(origin: string, source: Window | null): MessageEvent {
  return { origin, source, data: { event: "infoDelivery" } } as unknown as MessageEvent;
}

describe("youTubeEmbedSrc", () => {
  it("builds the trusted nocookie embed URL with the page origin", () => {
    expect(youTubeEmbedSrc("jNQXAC9IVRw", "http://localhost:5173")).toBe(
      "https://www.youtube-nocookie.com/embed/jNQXAC9IVRw?enablejsapi=1&origin=http://localhost:5173&playsinline=1",
    );
  });
});

describe("isTrustedPlayerMessage", () => {
  const trustedSource = {} as Window;

  it("accepts messages from the embed origin and the trusted iframe", () => {
    expect(isTrustedPlayerMessage(messageEvent(YOUTUBE_EMBED_ORIGIN, trustedSource), trustedSource)).toBe(true);
  });

  it("rejects foreign origins (arbitrary windows cannot drive the transcript)", () => {
    expect(isTrustedPlayerMessage(messageEvent("https://evil.example", trustedSource), trustedSource)).toBe(false);
  });

  it("rejects trusted-origin messages from an unexpected frame", () => {
    expect(isTrustedPlayerMessage(messageEvent(YOUTUBE_EMBED_ORIGIN, {} as Window), trustedSource)).toBe(false);
  });

  it("rejects messages when no trusted iframe is mounted", () => {
    expect(isTrustedPlayerMessage(messageEvent(YOUTUBE_EMBED_ORIGIN, trustedSource), null)).toBe(false);
  });
});

describe("postPlayerCommand", () => {
  it("addresses commands only to the trusted embed origin (never a wildcard target)", () => {
    const postMessage = vi.fn();
    const frame = { contentWindow: { postMessage } } as unknown as HTMLIFrameElement;
    postPlayerCommand(frame, { func: "seekTo", args: [1.5, true] });
    expect(postMessage).toHaveBeenCalledWith(
      JSON.stringify({ event: "command", func: "seekTo", args: [1.5, true] }),
      YOUTUBE_EMBED_ORIGIN,
    );
  });

  it("does nothing without a mounted frame", () => {
    expect(() => postPlayerCommand(null, { func: "pauseVideo" })).not.toThrow();
  });

  it("swallows posting failures", () => {
    const frame = {
      contentWindow: {
        postMessage: vi.fn(() => {
          throw new Error("not ready");
        }),
      },
    } as unknown as HTMLIFrameElement;
    expect(() => postPlayerCommand(frame, { func: "pauseVideo" })).not.toThrow();
  });
});
