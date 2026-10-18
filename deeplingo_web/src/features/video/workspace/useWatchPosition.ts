import { useCallback, useEffect, useRef, useState } from "react";

// Saves the watch position at most every SAVE_EVERY_MS while it changes, and at once on
// pause, when the tab hides or the page unloads, and when the workspace closes. The first
// settled server read decides the resume point; nothing is saved before it, and a failed
// read never overwrites a saved position with the start of the video.
export const SAVE_EVERY_MS = 10_000;
const MIN_CHANGE_MS = 1_000;

export function useWatchPosition({
  settled,
  savedPositionMs,
  positionMs,
  playing,
  heldPositionMs,
  seek,
  save,
}: {
  /** The workspace read finished (successfully or not). */
  settled: boolean;
  savedPositionMs: number | null;
  positionMs: number;
  playing: boolean;
  /** While a practice tool drives the player, the video position to keep (where it returns). */
  heldPositionMs: number | null;
  seek: (ms: number) => void;
  save: (ms: number, keepalive: boolean) => Promise<unknown>;
}) {
  const [resumedAt, setResumedAt] = useState<number | null>(null);
  const decidedRef = useRef(false);
  const lastSavedRef = useRef<number | null>(null);
  const timerRef = useRef<number | null>(null);
  const effective = heldPositionMs ?? positionMs;
  const currentRef = useRef(effective);
  currentRef.current = effective;
  const saveRef = useRef(save);
  saveRef.current = save;

  const flush = useCallback((keepalive = false) => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    if (!decidedRef.current) return;
    const ms = currentRef.current;
    const last = lastSavedRef.current;
    if (last === null ? ms === 0 : Math.abs(ms - last) < MIN_CHANGE_MS) return;
    lastSavedRef.current = ms;
    saveRef.current(ms, keepalive).catch(() => {
      // Not saved: let the next change try again. Position is never learning state.
      if (lastSavedRef.current === ms) lastSavedRef.current = last;
    });
  }, []);

  useEffect(() => {
    if (decidedRef.current || !settled) return;
    decidedRef.current = true;
    lastSavedRef.current = savedPositionMs;
    if (savedPositionMs !== null && savedPositionMs > 0) {
      seek(savedPositionMs);
      setResumedAt(savedPositionMs);
    }
  }, [settled, savedPositionMs, seek]);

  useEffect(() => {
    if (!decidedRef.current || timerRef.current !== null) return;
    timerRef.current = window.setTimeout(() => {
      timerRef.current = null;
      flush();
    }, SAVE_EVERY_MS);
  }, [effective, flush]);

  const wasPlaying = useRef(false);
  useEffect(() => {
    if (wasPlaying.current && !playing) flush();
    wasPlaying.current = playing;
  }, [playing, flush]);

  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === "hidden") flush(true);
    };
    const onPageHide = () => flush(true);
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pagehide", onPageHide);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pagehide", onPageHide);
      flush(true);
    };
  }, [flush]);

  return { resumedAt, clearResumed: () => setResumedAt(null) };
}
