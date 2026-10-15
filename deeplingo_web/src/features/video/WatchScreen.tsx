import { useEffect, useMemo, useRef, useState, useCallback } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { SegmentResolver } from "./segmentResolver";
import { partitionText } from "../../lib/unicode/codePoints";
import { TranscriptText, selectionSpan, type CodePointSpan } from "./TranscriptText";
import { ConceptSheet } from "../concept/ConceptSheet";
import { LookupSheet } from "../concept/LookupSheet";
import { prefersReducedMotion, resolveScrollBehavior } from "../../lib/motion";
import {
  playerPositionMs,
  postPlayerCommand,
  postPlayerListening,
  readPlayerMessage,
  youTubeEmbedSrc,
} from "../../lib/media";
import type { TranscriptSegmentView } from "../../lib/api/dto";

const UNSPACED = new Set(["zh", "ja", "th"]);

export function WatchScreen() {
  const { libraryItemId = "" } = useParams();
  const { playback } = useContainer();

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
  const transcript = transcriptQuery.data;

  const resolver = useMemo(
    () => (transcript ? new SegmentResolver(transcript.segments) : null),
    [transcript],
  );

  const [positionMs, setPositionMs] = useState(0);
  const [showTranslation, setShowTranslation] = useState(true);
  const [showRomanization, setShowRomanization] = useState(false);
  const [following, setFollowing] = useState(true);
  const [manualScroll, setManualScroll] = useState(false);
  const [conceptFor, setConceptFor] = useState<{ segment: TranscriptSegmentView; learningObjectId: string } | null>(null);
  const [lookupFor, setLookupFor] = useState<{ segment: TranscriptSegmentView; span: CodePointSpan } | null>(null);

  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const segmentRefs = useRef(new Map<string, HTMLDivElement>());
  const transcriptScrollRef = useRef<HTMLDivElement | null>(null);
  const suspendResumeTimer = useRef<number | null>(null);

  // Player -> React position sync via the YouTube widget protocol. The embed only streams
  // `infoDelivery` (currentTime) after the page says it is listening, so the handshake is
  // sent on load. Messages arrive as JSON strings and are applied only from the trusted
  // embed origin and iframe; commands are addressed only to the embed origin.
  useEffect(() => {
    function handleMessage(event: MessageEvent) {
      const message = readPlayerMessage(event, iframeRef.current?.contentWindow ?? null);
      if (!message) return;
      const position = playerPositionMs(message);
      if (position !== null) setPositionMs(position);
      if (message.event === "onStateChange" && message.info === 0) setPositionMs(0);
    }
    window.addEventListener("message", handleMessage);
    return () => window.removeEventListener("message", handleMessage);
  }, []);

  const activeSegment = resolver?.resolve(positionMs) ?? null;

  // Auto-follow scroll when active segment changes and follow is enabled.
  // Reduced-motion preference receives instant, non-animated scrolling.
  useEffect(() => {
    if (!activeSegment || !following || manualScroll) return;
    const node = segmentRefs.current.get(activeSegment.segment_id);
    const container = transcriptScrollRef.current;
    if (node && container) {
      const nodeTop = node.offsetTop;
      container.scrollTo({
        top: Math.max(nodeTop - container.clientHeight / 3, 0),
        behavior: resolveScrollBehavior(prefersReducedMotion()),
      });
    }
  }, [activeSegment, following, manualScroll]);

  const pause = useCallback(() => {
    postPlayerCommand(iframeRef.current, { func: "pauseVideo" });
  }, []);

  const seekTo = useCallback((ms: number) => {
    postPlayerCommand(iframeRef.current, { func: "seekTo", args: [ms / 1000, true] });
  }, []);

  function handleSegmentTap(segment: TranscriptSegmentView) {
    seekTo(segment.start_ms);
    setPositionMs(segment.start_ms);
  }

  function handleSuspension() {
    setManualScroll(true);
    setFollowing(false);
    if (suspendResumeTimer.current !== null) window.clearTimeout(suspendResumeTimer.current);
  }

  function restoreFollow() {
    setManualScroll(false);
    setFollowing(true);
  }

  function handleLookup(segment: TranscriptSegmentView, span: CodePointSpan) {
    pause();
    window.getSelection()?.removeAllRanges();
    setLookupFor({ segment, span });
  }

  function handleOccurrenceTap(segment: TranscriptSegmentView, learningObjectIds: string[]) {
    if (learningObjectIds.length === 0) return;
    pause();
    if (learningObjectIds.length === 1) {
      setConceptFor({ segment, learningObjectId: learningObjectIds[0] });
      return;
    }
    setConceptFor({ segment, learningObjectId: learningObjectIds.join("|") });
  }

  return (
    <section className="watch-layout">
      <div className="watch-left stack">
        <div className="page-head">
          <h1>{video ? video.title : "Watch"}</h1>
          <Link className="btn ghost" to={`/library/videos/${libraryItemId}`}>
            Back to detail
          </Link>
        </div>

        {playableQuery.isLoading ? <p role="status">Loading video…</p> : null}
        {playableQuery.isError ? (
          <div className="card error-card" role="alert">
            <p>We could not load this video.</p>
            <button type="button" className="btn secondary" onClick={() => playableQuery.refetch()}>
              Retry video
            </button>
          </div>
        ) : null}

        {video ? (
          <div className="player-frame">
            <iframe
              ref={iframeRef}
              title={video.title}
              src={youTubeEmbedSrc(video.external_video_id, window.location.origin)}
              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
              allowFullScreen
              onLoad={() => postPlayerListening(iframeRef.current)}
            />
          </div>
        ) : null}

        {transcriptQuery.isLoading ? <p role="status">Loading transcript…</p> : null}
        {transcriptQuery.isError ? (
          <div className="card error-card" role="alert">
            <p>The transcript could not be loaded.</p>
            <button type="button" className="btn secondary" onClick={() => transcriptQuery.refetch()}>
              Retry transcript
            </button>
          </div>
        ) : null}

        {transcript && (transcript.segments.some((s) => s.translation) || transcript.segments.some((s) => s.romanizations.length > 0)) ? (
          <div className="row">
            {transcript.segments.some((s) => s.translation) ? (
              <label className="toggle">
                <input
                  type="checkbox"
                  checked={showTranslation}
                  onChange={(e) => setShowTranslation(e.target.checked)}
                />
                Translation
              </label>
            ) : null}
            {transcript.segments.some((s) => s.romanizations.length > 0) ? (
              <label className="toggle">
                <input
                  type="checkbox"
                  checked={showRomanization}
                  onChange={(e) => setShowRomanization(e.target.checked)}
                />
                Romanization
              </label>
            ) : null}
          </div>
        ) : null}
      </div>

      {transcript ? (
        <div className="watch-right">
          <div className="row between">
            <span className="muted small">Transcript</span>
            {!following ? (
              <button type="button" className="btn ghost small" onClick={restoreFollow}>
                Follow playback
              </button>
            ) : null}
          </div>
          <div
            className="transcript-scroll"
            ref={transcriptScrollRef}
            role="region"
            aria-label="Transcript"
            onWheel={handleSuspension}
            onTouchMove={handleSuspension}
          >
            {transcript.segments.map((segment) => (
              <TranscriptRow
                key={segment.segment_id}
                segment={segment}
                active={activeSegment?.segment_id === segment.segment_id}
                showTranslation={showTranslation}
                showRomanization={showRomanization}
                registerRef={(node) => {
                  if (node) segmentRefs.current.set(segment.segment_id, node);
                  else segmentRefs.current.delete(segment.segment_id);
                }}
                unspaced={UNSPACED.has(transcript.language_code)}
                onTap={() => handleSegmentTap(segment)}
                onOccurrenceTap={(ids) => handleOccurrenceTap(segment, ids)}
                onLookup={(span) => handleLookup(segment, span)}
              />
            ))}
          </div>
        </div>
      ) : null}

      {conceptFor ? (
        <ConceptSheet
          libraryItemId={libraryItemId}
          learningObjectId={conceptFor.learningObjectId}
          onClose={() => setConceptFor(null)}
        />
      ) : null}

      {lookupFor ? (
        <LookupSheet
          libraryItemId={libraryItemId}
          segment={lookupFor.segment}
          span={lookupFor.span}
          onClose={() => setLookupFor(null)}
        />
      ) : null}
    </section>
  );
}

function TranscriptRow({
  segment,
  active,
  showTranslation,
  showRomanization,
  registerRef,
  unspaced,
  onTap,
  onOccurrenceTap,
  onLookup,
}: {
  segment: TranscriptSegmentView;
  active: boolean;
  showTranslation: boolean;
  showRomanization: boolean;
  registerRef: (node: HTMLDivElement | null) => void;
  unspaced: boolean;
  onTap: () => void;
  onOccurrenceTap: (learningObjectIds: string[]) => void;
  onLookup: (span: CodePointSpan) => void;
}) {
  const textRef = useRef<HTMLDivElement | null>(null);
  // A text selection inside this sentence is looked up instead of seeking the video.
  function lookupSelection(): boolean {
    const span = textRef.current ? selectionSpan(textRef.current) : null;
    if (span) onLookup(span);
    return span !== null;
  }
  const romanization = showRomanization && segment.romanizations.length > 0 ? segment.romanizations[0].text : null;
  const translation = showTranslation && segment.translation ? segment.translation.text : null;
  return (
    <div
      ref={registerRef}
      className={active ? "transcript-row active" : "transcript-row"}
      onClick={() => {
        if (!lookupSelection()) onTap();
      }}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onTap();
        }
      }}
    >
      <div ref={textRef}>
        <TranscriptText
          text={segment.text}
          occurrences={segment.learning_objects}
          unspaced={unspaced}
          onOccurrenceTap={onOccurrenceTap}
          onWordTap={onLookup}
        />
      </div>
      {romanization ? <p className="romanization">{romanization}</p> : null}
      {translation && segment.translation ? (
        <p className="translation" lang={segment.translation.language_code}>
          {translation}
        </p>
      ) : null}
    </div>
  );
}

export { partitionText };
