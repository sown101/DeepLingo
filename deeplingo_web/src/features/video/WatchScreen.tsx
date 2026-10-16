import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { SegmentResolver } from "./segmentResolver";
import { partitionText } from "../../lib/unicode/codePoints";
import { TranscriptText, selectionSpan, type CodePointSpan } from "./TranscriptText";
import { ConceptSheet } from "../concept/ConceptSheet";
import { LookupSheet } from "../concept/LookupSheet";
import { prefersReducedMotion, resolveScrollBehavior } from "../../lib/motion";
import { youTubeEmbedSrc } from "../../lib/media";
import type { TranscriptSegmentView } from "../../lib/api/dto";
import { useWatchPlayer } from "./useWatchPlayer";
import { DictationPanel } from "./dictation/DictationPanel";
import { ShadowingPanel, shadowingSegments } from "../speaking/ShadowingPanel";

const UNSPACED = new Set(["zh", "ja", "th"]);
const MODES = [
  { id: "transcript", label: "Transcript" },
  { id: "dictation", label: "Dictation" },
  { id: "shadowing", label: "Shadowing" },
] as const;
type Mode = (typeof MODES)[number]["id"];

function modeOf(value: string | null): Mode {
  return MODES.some((mode) => mode.id === value) ? (value as Mode) : "transcript";
}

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

  const player = useWatchPlayer();
  const { positionMs } = player;
  const [searchParams, setSearchParams] = useSearchParams();
  const mode = modeOf(searchParams.get("mode"));
  const [showTranslation, setShowTranslation] = useState(true);
  const [showRomanization, setShowRomanization] = useState(false);
  const [following, setFollowing] = useState(true);
  const [manualScroll, setManualScroll] = useState(false);
  const [conceptFor, setConceptFor] = useState<{ segment: TranscriptSegmentView; learningObjectId: string } | null>(null);
  const [lookupFor, setLookupFor] = useState<{ segment: TranscriptSegmentView; span: CodePointSpan } | null>(null);

  const segmentRefs = useRef(new Map<string, HTMLDivElement>());
  const transcriptScrollRef = useRef<HTMLDivElement | null>(null);
  const suspendResumeTimer = useRef<number | null>(null);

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

  const { pause } = player;

  function handleSegmentTap(segment: TranscriptSegmentView) {
    player.seek(segment.start_ms);
  }

  function selectMode(next: Mode) {
    pause();
    setSearchParams(next === "transcript" ? {} : { mode: next }, { replace: true });
  }

  const unspaced = transcript ? UNSPACED.has(transcript.language_code) : false;
  const practiceSegments = useMemo(
    () => (transcript ? transcript.segments.filter((segment) => segment.text.trim()) : []),
    [transcript],
  );
  const shadowable = useMemo(() => (transcript ? shadowingSegments(transcript.segments) : []), [transcript]);
  // Practice starts at the sentence being watched.
  const startAt = (list: TranscriptSegmentView[]) =>
    Math.max(0, list.findIndex((segment) => segment.end_ms > positionMs));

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
              ref={player.iframeRef}
              title={video.title}
              src={youTubeEmbedSrc(video.external_video_id, window.location.origin)}
              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
              allowFullScreen
              onLoad={player.onLoad}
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
          <div className="mode-tabs" role="tablist" aria-label="Practice mode">
            {MODES.map((item) => (
              <button
                key={item.id}
                type="button"
                role="tab"
                id={`mode-${item.id}`}
                aria-selected={mode === item.id}
                aria-controls="mode-panel"
                className={mode === item.id ? "mode-tab active" : "mode-tab"}
                onClick={() => selectMode(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div id="mode-panel" role="tabpanel" aria-labelledby={`mode-${mode}`} className="mode-panel">
          {mode === "dictation" ? (
            <DictationPanel
              key={`dictation-${libraryItemId}`}
              segments={practiceSegments}
              languageCode={transcript.language_code}
              unspaced={unspaced}
              startIndex={startAt(practiceSegments)}
              player={player}
            />
          ) : mode === "shadowing" ? (
            <ShadowingPanel
              key={`shadowing-${libraryItemId}`}
              libraryItemId={libraryItemId}
              segments={shadowable}
              languageCode={transcript.language_code}
              startIndex={startAt(shadowable)}
              player={player}
            />
          ) : (
          <>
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
                unspaced={unspaced}
                onTap={() => handleSegmentTap(segment)}
                onOccurrenceTap={(ids) => handleOccurrenceTap(segment, ids)}
                onLookup={(span) => handleLookup(segment, span)}
              />
            ))}
          </div>
          </>
          )}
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
