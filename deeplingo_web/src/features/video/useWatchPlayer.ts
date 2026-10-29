import { useCallback, useEffect, useRef, useState } from "react";
import {
  playerIsPlaying,
  playerPositionMs,
  postPlayerCommand,
  postPlayerListening,
  readPlayerMessage,
} from "../../lib/media";

// The watch page's single YouTube player, shared by the transcript, dictation and
// shadowing modes. Position and state come only from the trusted embed (see lib/media).
// `playClip` plays one sentence and pauses at its end; commands sent before the player is
// ready wait for `onReady`.
export function useWatchPlayer() {
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const [positionMs, setPositionMs] = useState(0);
  const [playing, setPlaying] = useState(false);
  const readyRef = useRef(false);
  const queuedRef = useRef<(() => void) | null>(null);
  const clipRef = useRef<{ endMs: number; onEnd?: () => void } | null>(null);

  const send = useCallback((func: string, args: unknown[] = []) => {
    postPlayerCommand(iframeRef.current, { func, args });
  }, []);

  const whenReady = useCallback((action: () => void) => {
    if (readyRef.current) action();
    else queuedRef.current = action;
  }, []);

  useEffect(() => {
    function onMessage(event: MessageEvent) {
      const message = readPlayerMessage(event, iframeRef.current?.contentWindow ?? null);
      if (!message) return;
      if (message.event === "onReady" || message.event === "initialDelivery") {
        readyRef.current = true;
        const queued = queuedRef.current;
        queuedRef.current = null;
        queued?.();
      }
      const state = playerIsPlaying(message);
      if (state !== null) setPlaying(state);
      const position = playerPositionMs(message);
      if (position !== null) {
        setPositionMs(position);
        const clip = clipRef.current;
        // Positions arrive about every 250 ms; stop a little early rather than run on.
        if (clip && position >= clip.endMs - 120) {
          clipRef.current = null;
          postPlayerCommand(iframeRef.current, { func: "pauseVideo" });
          setPlaying(false);
          clip.onEnd?.();
        }
      }
      if (message.event === "onStateChange" && message.info === 0) setPositionMs(0);
    }
    window.addEventListener("message", onMessage);
    const frame = iframeRef.current;
    return () => {
      window.removeEventListener("message", onMessage);
      postPlayerCommand(frame, { func: "pauseVideo" });
    };
  }, []);

  const onLoad = useCallback(() => postPlayerListening(iframeRef.current), []);

  const pause = useCallback(() => {
    clipRef.current = null;
    send("pauseVideo");
  }, [send]);

  const play = useCallback(() => {
    clipRef.current = null;
    send("playVideo");
  }, [send]);

  const seek = useCallback((ms: number) => {
    clipRef.current = null;
    whenReady(() => send("seekTo", [ms / 1000, true]));
    setPositionMs(ms);
  }, [send, whenReady]);

  const playClip = useCallback((startMs: number, endMs: number, onEnd?: () => void) => {
    clipRef.current = { endMs, onEnd };
    whenReady(() => {
      send("seekTo", [startMs / 1000, true]);
      send("playVideo");
    });
  }, [send, whenReady]);

  const setRate = useCallback((rate: number) => {
    whenReady(() => send("setPlaybackRate", [rate]));
  }, [send, whenReady]);

  return { iframeRef, onLoad, positionMs, setPositionMs, playing, pause, play, seek, playClip, setRate };
}
