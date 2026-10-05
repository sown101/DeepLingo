// Trusted YouTube embed/message boundary.
//
// Watch and dictation embed only backend-validated video IDs through the
// youtube-nocookie.com embed origin. The player posts lifecycle/position
// messages back to the page; the page must apply them only from the trusted
// embed origin and only from the trusted iframe, and must address commands
// only to that origin (never a wildcard target).

export const YOUTUBE_EMBED_ORIGIN = "https://www.youtube-nocookie.com";

export function youTubeEmbedSrc(externalVideoId: string, pageOrigin: string): string {
  return `${YOUTUBE_EMBED_ORIGIN}/embed/${externalVideoId}?enablejsapi=1&origin=${pageOrigin}&playsinline=1`;
}

export function isTrustedPlayerMessage(
  event: MessageEvent,
  expectedSource: Window | null,
): boolean {
  if (event.origin !== YOUTUBE_EMBED_ORIGIN) return false;
  if (expectedSource === null || event.source !== expectedSource) return false;
  return true;
}

// Ask the embed to stream state/position events back (YouTube widget protocol).
export function postPlayerListening(frame: HTMLIFrameElement | null): void {
  try {
    frame?.contentWindow?.postMessage(
      JSON.stringify({ event: "listening", id: 1, channel: "widget" }),
      YOUTUBE_EMBED_ORIGIN,
    );
  } catch {
    // a not-yet-ready frame is non-fatal
  }
}

export function postPlayerCommand(
  frame: HTMLIFrameElement | null,
  command: { func: string; args?: unknown[] },
): void {
  try {
    frame?.contentWindow?.postMessage(
      JSON.stringify({ event: "command", func: command.func, args: command.args ?? [] }),
      YOUTUBE_EMBED_ORIGIN,
    );
  } catch {
    // posting to a not-yet-ready or cross-origin frame is non-fatal
  }
}
