import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { ApiError } from "../../lib/api/errors";
import { MicrophoneError, startPcmRecorder, type PcmRecorder } from "../../lib/audio/pcmRecorder";
import { encodeWav, pcmDurationMs } from "../../lib/audio/wav";
import {
  isTrustedPlayerMessage,
  postPlayerCommand,
  postPlayerListening,
  youTubeEmbedSrc,
} from "../../lib/media";
import type { TranscriptSegmentView } from "../../lib/api/dto";
import type { ShadowingAssessment } from "./speakingModels";
import { BAND_COPY, ScoreBars, ScoreRing, WordFeedback, speakingErrorMessage } from "./SpeakingFeedback";

type Phase = "idle" | "recording" | "assessing";

const MIN_ATTEMPT_MS = 400;

export function ShadowingScreen() {
  const { libraryItemId = "" } = useParams();
  const { playback, speaking } = useContainer();
  const playableQuery = useQuery({
    queryKey: ["playable", libraryItemId],
    queryFn: () => playback.getPlayableVideo(libraryItemId),
    enabled: libraryItemId.length > 0,
    retry: false,
  });
  const transcriptQuery = useQuery({
    queryKey: ["transcript", libraryItemId],
    queryFn: () => playback.getTranscript(libraryItemId),
    enabled: libraryItemId.length > 0,
    retry: false,
  });
  const video = playableQuery.data;
  const segments = useMemo(
    () => (transcriptQuery.data?.segments ?? []).filter((segment) => segment.end_ms - segment.start_ms <= 30_000),
    [transcriptQuery.data],
  );

  const [index, setIndex] = useState(0);
  const [phase, setPhase] = useState<Phase>("idle");
  const [playing, setPlaying] = useState(false);
  const [level, setLevel] = useState(0);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [showTranslation, setShowTranslation] = useState(false);
  const [results, setResults] = useState<Record<string, ShadowingAssessment>>({});
  const [recordingUrl, setRecordingUrl] = useState<string | null>(null);

  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const recorderRef = useRef<PcmRecorder | null>(null);
  const timerRef = useRef<number | null>(null);
  const generationRef = useRef(0);
  const startingRef = useRef(false);

  const segment: TranscriptSegmentView | undefined = segments[index];
  const result = segment ? results[segment.segment_id] : undefined;
  const maxAttemptMs = segment ? Math.min(55_000, Math.max(6_000, 2 * (segment.end_ms - segment.start_ms) + 2_000)) : 0;

  useEffect(() => {
    function onMessage(event: MessageEvent) {
      if (!isTrustedPlayerMessage(event, iframeRef.current?.contentWindow ?? null)) return;
      let data: unknown = event.data;
      if (typeof data === "string") {
        try {
          data = JSON.parse(data);
        } catch {
          return;
        }
      }
      const message = data as { event?: string; info?: unknown };
      if (message?.event === "onStateChange" && typeof message.info === "number") {
        setPlaying(message.info === 1 || message.info === 3);
      }
    }
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  const clearTimer = () => {
    if (timerRef.current !== null) window.clearInterval(timerRef.current);
    timerRef.current = null;
  };

  // The effect below revokes each replaced or unmounted object URL.
  const replaceRecordingUrl = useCallback((next: string | null) => setRecordingUrl(next), []);

  useEffect(() => () => {
    generationRef.current += 1;
    clearTimer();
    recorderRef.current?.dispose();
    postPlayerCommand(iframeRef.current, { func: "pauseVideo" });
  }, []);

  useEffect(() => () => {
    if (recordingUrl) URL.revokeObjectURL(recordingUrl);
  }, [recordingUrl]);

  function listen() {
    if (!video || !segment) return;
    postPlayerCommand(iframeRef.current, {
      func: "loadVideoById",
      args: [{ videoId: video.external_video_id, startSeconds: segment.start_ms / 1000, endSeconds: segment.end_ms / 1000 }],
    });
  }

  async function startRecording() {
    if (!segment || phase !== "idle" || startingRef.current || recorderRef.current) return;
    setError(null);
    postPlayerCommand(iframeRef.current, { func: "pauseVideo" });
    startingRef.current = true;
    const generation = generationRef.current;
    try {
      const recorder = await startPcmRecorder(setLevel);
      if (generation !== generationRef.current) {
        // Unmounted or moved on while the permission prompt was open.
        recorder.dispose();
        return;
      }
      recorderRef.current = recorder;
    } catch (cause) {
      setError(cause instanceof MicrophoneError && cause.kind === "denied"
        ? "Microphone access was blocked. Allow the microphone in your browser settings and try again."
        : "No microphone is available in this browser.");
      return;
    } finally {
      startingRef.current = false;
    }
    const startedAt = performance.now();
    setElapsedMs(0);
    setPhase("recording");
    timerRef.current = window.setInterval(() => {
      const elapsed = performance.now() - startedAt;
      setElapsedMs(elapsed);
      if (elapsed >= maxAttemptMs) void stopRecording();
    }, 100);
  }

  async function stopRecording() {
    const recorder = recorderRef.current;
    if (!recorder || !segment) return;
    recorderRef.current = null;
    clearTimer();
    const samples = recorder.stop();
    if (pcmDurationMs(samples) < MIN_ATTEMPT_MS) {
      setPhase("idle");
      setError("That was too short. Say the whole sentence, then press Stop.");
      return;
    }
    replaceRecordingUrl(URL.createObjectURL(encodeWav(samples)));
    setPhase("assessing");
    const generation = ++generationRef.current;
    const segmentId = segment.segment_id;
    try {
      const assessment = await speaking.assessShadowing(libraryItemId, segmentId, samples);
      if (generation !== generationRef.current) return;
      setResults((previous) => ({ ...previous, [segmentId]: assessment }));
    } catch (cause) {
      if (generation !== generationRef.current) return;
      setError(speakingErrorMessage(cause instanceof ApiError ? cause : null));
    } finally {
      if (generation === generationRef.current) setPhase("idle");
    }
  }

  function go(next: number) {
    if (phase !== "idle" || next < 0 || next >= segments.length) return;
    generationRef.current += 1;
    setIndex(next);
    setError(null);
    replaceRecordingUrl(null);
  }

  const loading = playableQuery.isLoading || transcriptQuery.isLoading;
  const failed = playableQuery.isError || transcriptQuery.isError;

  return (
    <section className="stack shadowing-screen">
      <div className="page-head">
        <div>
          <p className="eyebrow">Shadowing</p>
          <h1>{video?.title ?? "Shadowing"}</h1>
        </div>
        <Link className="btn ghost" to={`/library/videos/${libraryItemId}`}>Back to detail</Link>
      </div>

      {loading ? <p role="status">Loading sentences…</p> : null}
      {failed ? (
        <div className="card error-card" role="alert">
          <p>This video's sentences could not be loaded.</p>
          <button type="button" className="btn secondary" onClick={() => { void playableQuery.refetch(); void transcriptQuery.refetch(); }}>
            Retry
          </button>
        </div>
      ) : null}
      {!loading && !failed && segments.length === 0 ? (
        <div className="card empty-state"><h2>No sentences to shadow</h2><p className="muted">This transcript has no usable sentences.</p></div>
      ) : null}

      {video && segment ? (
        <div className="shadowing-layout">
          <div className="stack">
            <div className="player-frame">
              <iframe
                ref={iframeRef}
                title={video.title}
                src={youTubeEmbedSrc(video.external_video_id, window.location.origin)}
                allow="accelerometer; autoplay; encrypted-media; gyroscope; picture-in-picture"
                onLoad={() => postPlayerListening(iframeRef.current)}
              />
            </div>
            <p className="small muted">Listen to the sentence, then repeat it out loud — copy the rhythm and intonation, not just the words.</p>
            <ol className="sentence-list" aria-label="Sentences">
              {segments.map((item, i) => (
                <li key={i}>
                  <button
                    type="button"
                    className={i === index ? "sentence-item active" : i < index ? "sentence-item done" : "sentence-item"}
                    aria-current={i === index ? "true" : undefined}
                    disabled={phase !== "idle"}
                    onClick={() => go(i)}
                    lang={transcriptQuery.data?.language_code}
                  >
                    <span className="sentence-num" aria-hidden="true">{i + 1}</span>
                    <span>{item.text}</span>
                  </button>
                </li>
              ))}
            </ol>
          </div>

          <div className="card stack shadowing-panel">
            <div className="row between">
              <span className="muted small">Sentence {index + 1} of {segments.length}</span>
              <div className="row">
                <button type="button" className="btn ghost small" onClick={() => go(index - 1)} disabled={index === 0 || phase !== "idle"}>Previous</button>
                <button type="button" className="btn ghost small" onClick={() => go(index + 1)} disabled={index >= segments.length - 1 || phase !== "idle"}>Next</button>
              </div>
            </div>

            <p className="shadowing-sentence" lang={transcriptQuery.data?.language_code}>{segment.text}</p>
            {segment.translation ? (
              <label className="toggle small">
                <input type="checkbox" checked={showTranslation} onChange={(event) => setShowTranslation(event.target.checked)} />
                Show translation
              </label>
            ) : null}
            {showTranslation && segment.translation ? (
              <p className="translation" lang={segment.translation.language_code}>{segment.translation.text}</p>
            ) : null}

            <div className="row">
              <button type="button" className="btn secondary" onClick={listen} disabled={phase !== "idle"}>
                {playing ? "Playing…" : "Listen"}
              </button>
              {phase === "recording" ? (
                <button type="button" className="btn record recording" onClick={() => void stopRecording()}>
                  Stop · {(elapsedMs / 1000).toFixed(1)}s
                </button>
              ) : (
                <button type="button" className="btn record" onClick={() => void startRecording()} disabled={phase !== "idle"}>
                  {phase === "assessing" ? "Scoring…" : result ? "Record again" : "Record"}
                </button>
              )}
            </div>
            {phase === "recording" ? (
              <div className="mic-meter" role="meter" aria-label="Microphone level" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(level * 100)}>
                <span style={{ width: `${Math.round(level * 100)}%` }} />
              </div>
            ) : null}
            {error ? <p className="banner error" role="alert">{error}</p> : null}
            {phase === "assessing" ? <p role="status" className="muted">Checking your pronunciation…</p> : null}

            {result ? (
              <div className="stack shadowing-result" aria-live="polite">
                <div className="row">
                  <ScoreRing value={result.scores.pronunciation} label="Pronunciation" />
                  <div className="stack tight">
                    <strong>{BAND_COPY[result.band].title}</strong>
                    <span className="muted small">{BAND_COPY[result.band].hint}</span>
                  </div>
                </div>
                <ScoreBars scores={result.scores} />
                <WordFeedback words={result.words} />
                {recordingUrl ? (
                  <div className="stack tight">
                    <span className="small muted">Your recording</span>
                    <audio controls src={recordingUrl} />
                  </div>
                ) : null}
                <div className="row">
                  <button type="button" className="btn primary" onClick={() => go(index + 1)} disabled={index >= segments.length - 1}>
                    Next sentence
                  </button>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </section>
  );
}
