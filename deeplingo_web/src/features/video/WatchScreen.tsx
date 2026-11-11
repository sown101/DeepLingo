import { useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { createPortal } from "react-dom";
import { AgentPanelContext } from "../../app/AgentPanelContext";
import { VideoAgentPanel } from "./VideoAgentPanel";
import "./watch.css";
import { SegmentedControl } from "../../design/Controls";
import { Icon } from "../../design/Icon";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { SegmentResolver } from "./segmentResolver";
import { partitionText } from "../../lib/unicode/codePoints";
import { TranscriptText, selectionSpan, type CodePointSpan } from "./TranscriptText";
import { ConceptSheet } from "../concept/ConceptSheet";
import { LookupSheet } from "../concept/LookupSheet";
import { GrammarSheet } from "./grammar/GrammarSheet";
import type { GrammarScope } from "./grammar/grammarModels";
import { prefersReducedMotion, resolveScrollBehavior } from "../../lib/motion";
import { youTubeEmbedSrc } from "../../lib/media";
import { ApiError } from "../../lib/api/errors";
import type { TranscriptSegmentView } from "../../lib/api/dto";
import type { VideoPart } from "./workspace/videoParts";
import { useWatchPlayer } from "./useWatchPlayer";
import { DictationPanel, type DictationCheck } from "./dictation/DictationPanel";
import { ShadowingPanel, shadowingSegments } from "../speaking/ShadowingPanel";
import { QuestionsPanel } from "./questions/QuestionsPanel";
import type { PracticeSuggestion } from "../companion/companionModels";
import {
  formatClock,
  preparationInProgress,
  regionSegments,
  type RegionPreparationView,
  type VideoWorkspaceView,
} from "./workspace/workspaceModels";
import { useWatchPosition } from "./workspace/useWatchPosition";
import { SessionSummaryCard } from "./workspace/SessionSummaryCard";
import type { SessionSummary, SummaryPart } from "./workspace/sessionSummary";
import { partAfter, partAt } from "./workspace/videoParts";
import { T, useT, tr } from "../../i18n/i18n";

const UNSPACED = new Set(["zh", "ja", "th"]);
const WORKSPACE_RETRY_MS = 30_000;
// M1 S2: while the study part is being prepared on the server, read its status again.
const PREPARATION_POLL_MS = 5_000;
// The workspace panel. Dictation and Shadowing are tools: they drive the shared player and,
// when closed, return it to where the learner was watching.
const TABS = [
  { id: "watch", label: "Transcript", tool: false },
  { id: "dictation", label: "Dictation", tool: true },
  { id: "shadowing", label: "Shadowing", tool: true },
  { id: "questions", label: "Questions", tool: false },
] as const;
type Tab = (typeof TABS)[number]["id"] | "watch";

function tabOf(value: string | null): Tab {
  return TABS.some((tab) => tab.id === value) ? (value as Tab) : "watch";
}

function isTool(tab: Tab): boolean {
  return TABS.some((item) => item.id === tab && item.tool);
}

export function workspaceQueryKey(libraryItemId: string) {
  return ["video-workspace", libraryItemId] as const;
}

// One workspace per Library item: a new item starts with fresh player and panel state.
const partKey = (part: { start_segment_id: string; end_segment_id: string }) =>
  `${part.start_segment_id}-${part.end_segment_id}`;

export function WatchScreen() {
  const { libraryItemId = "" } = useParams();
  return <VideoWorkspace key={libraryItemId} libraryItemId={libraryItemId} />;
}


function VideoWorkspace({ libraryItemId }: { libraryItemId: string }) {
  const t = useT();
  const { playback } = useContainer();
  const agentPanel = useContext(AgentPanelContext);
  const queryClient = useQueryClient();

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
  // Always read fresh: the resume point may have moved on another tab or device. A failed
  // read is retried in the background; until one succeeds nothing is saved.
  const workspaceQuery = useQuery({
    queryKey: workspaceQueryKey(libraryItemId),
    queryFn: () => playback.getWorkspace(libraryItemId),
    enabled: libraryItemId.length > 0,
    retry: false,
    staleTime: 0,
    gcTime: 0,
    refetchInterval: (query) =>
      query.state.status === "error"
        ? WORKSPACE_RETRY_MS
        : preparationInProgress(query.state.data?.region?.preparation)
          ? PREPARATION_POLL_MS
          : false,
  });

  // 2026-11-05: the study region opens on a part cut by AI, so the learner never has to choose one first.
  const partsQuery = useQuery({
    queryKey: ["video-parts", libraryItemId],
    queryFn: () => playback.getParts(libraryItemId),
    enabled: libraryItemId.length > 0 && transcriptQuery.isSuccess,
    retry: false,
    staleTime: Infinity,
  });

  const video = playableQuery.data;
  const transcript = transcriptQuery.data;
  const workspace = workspaceQuery.data;
  const parts = partsQuery.data?.parts;

  const resolver = useMemo(
    () => (transcript ? new SegmentResolver(transcript.segments) : null),
    [transcript],
  );

  const player = useWatchPlayer();
  const { positionMs, pause, seek } = player;
  // The agent paused the video for the learner; it stays paused until they resume it.
  const [agentHold, setAgentHold] = useState(false);
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = tabOf(searchParams.get("mode"));
  // M1 S7d: "Xem ngữ cảnh" from Quick review opens the video at that sentence (?at=ms).
  const atMs = contextStart(searchParams.get("at"));
  const [heldMs, setHeldMs] = useState<number | null>(null);
  const [showTranslation, setShowTranslation] = useState(true);
  const [showRomanization, setShowRomanization] = useState(false);
  const [following, setFollowing] = useState(true);
  const [manualScroll, setManualScroll] = useState(false);
  const [conceptFor, setConceptFor] = useState<{ segment: TranscriptSegmentView; learningObjectId: string } | null>(null);
  const [lookupFor, setLookupFor] = useState<{ segment: TranscriptSegmentView; span: CodePointSpan } | null>(null);
  const [grammarFor, setGrammarFor] = useState<{
    segment: TranscriptSegmentView; span: CodePointSpan; scope: GrammarScope;
  } | null>(null);
  const [regionSaving, setRegionSaving] = useState(false);
  const [regionError, setRegionError] = useState<string | null>(null);
  // M1 S3: the sentence a companion suggestion opened a tool on, until the tool is closed.
  const [practiceFrom, setPracticeFrom] = useState<string | null>(null);
  // M1 S7: the end-of-session summary. One ID per Finish until it succeeds, so a retry is stored once.
  const [summary, setSummary] = useState<SessionSummary | null>(null);
  const [finishing, setFinishing] = useState(false);
  const [finishError, setFinishError] = useState<string | null>(null);
  const finishId = useRef<string | null>(null);

  const segmentRefs = useRef(new Map<string, HTMLDivElement>());
  const transcriptScrollRef = useRef<HTMLDivElement | null>(null);

  const workspaceSettled = workspaceQuery.status !== "pending";
  const save = useCallback(
    (ms: number, keepalive: boolean) => playback.saveWatchPosition(libraryItemId, ms, { keepalive }),
    [playback, libraryItemId],
  );
  // With a tool open the resume point is where the tool returns, not where its clip plays.
  const moveWatched = useCallback(
    (ms: number) => (isTool(tab) ? setHeldMs(ms) : seek(ms)),
    [tab, seek],
  );
  const resume = useWatchPosition({
    status: video === undefined ? "pending" : workspaceQuery.status,
    savedPositionMs: atMs ?? workspace?.position_ms ?? null,
    positionMs,
    playing: player.playing,
    heldPositionMs: heldMs,
    seek: moveWatched,
    save,
  });
  const { resumedAt, clearResumed } = resume;

  // Opened straight into a tool (a deep link): it returns to the resume point.
  useEffect(() => {
    if (isTool(tab) && heldMs === null && workspaceSettled && video !== undefined) {
      setHeldMs(workspace?.position_ms ?? positionMs);
    }
  }, [tab, heldMs, workspaceSettled, video, workspace, positionMs]);

  const activeSegment = resolver?.resolve(positionMs) ?? null;
  const activeSegmentId = useRef<string | null>(null);
  activeSegmentId.current = activeSegment?.segment_id ?? null;
  const onAgentSegmentChange = agentPanel?.onSegmentChange;
  useEffect(() => {
    onAgentSegmentChange?.(activeSegment?.segment_id ?? null);
    return () => onAgentSegmentChange?.(null);
  }, [onAgentSegmentChange, activeSegment?.segment_id]);
  const watching = useMemo(() => ({
    item: libraryItemId,
    segmentId: () => activeSegmentId.current,
    onTalk: () => { pause(); setAgentHold(true); },
  }), [libraryItemId, pause]);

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
  }, [activeSegment, following, manualScroll, tab]);

  // Changing tabs never reloads the player. Opening a tool remembers the video position;
  // closing it returns the player there, paused.
  function selectTab(next: Tab) {
    if (!isTool(next)) setPracticeFrom(null);
    if (next === tab) return;
    if (isTool(next)) {
      pause();
      if (!isTool(tab)) setHeldMs(positionMs);
    } else if (isTool(tab)) {
      pause();
      if (heldMs !== null) seek(heldMs);
      setHeldMs(null);
    }
    setSearchParams(next === "watch" ? {} : { mode: next }, { replace: true });
  }

  const unspaced = transcript ? UNSPACED.has(transcript.language_code) : false;
  const region = workspace?.region ?? null;
  const inRegion = useMemo(
    () => new Set(transcript ? regionSegments(transcript.segments, region).map((segment) => segment.segment_id) : []),
    [transcript, region],
  );
  // Tools practise the study region when one is chosen, otherwise the whole transcript.
  const toolSource = useMemo(() => {
    if (!transcript) return [];
    const scoped = regionSegments(transcript.segments, region);
    return scoped.length > 0 ? scoped : transcript.segments;
  }, [transcript, region]);
  const practiceSegments = useMemo(() => toolSource.filter((segment) => segment.text.trim()), [toolSource]);
  const shadowable = useMemo(() => shadowingSegments(toolSource), [toolSource]);
  const watchedMs = heldMs ?? positionMs;
  // Practice starts at the sentence the companion suggested, else the one being watched (or the
  // region's first sentence).
  const startAt = (list: TranscriptSegmentView[]) => {
    const suggested = practiceFrom ? list.findIndex((segment) => segment.segment_id === practiceFrom) : -1;
    return suggested >= 0 ? suggested : Math.max(0, list.findIndex((segment) => segment.end_ms > watchedMs));
  };
  const toolKey = `${region ? `${region.start_segment_id}-${region.end_segment_id}` : "all"}-${practiceFrom ?? ""}`;

  // The companion only suggests: the tool opens when the learner chooses it.
  function openPractice(suggestion: PracticeSuggestion) {
    setPracticeFrom(suggestion.segment_id);
    selectTab(suggestion.tool);
  }

  function handleSuspension() {
    setManualScroll(true);
    setFollowing(false);
  }

  function restoreFollow() {
    setManualScroll(false);
    setFollowing(true);
  }

  function handleSegmentTap(segment: TranscriptSegmentView) {
    seek(segment.start_ms);
  }

  async function finishSession() {
    if (finishing) return;
    pause();
    setFinishing(true);
    setFinishError(null);
    finishId.current ??= crypto.randomUUID();
    try {
      setSummary(await playback.summarizeSession(libraryItemId, finishId.current));
      finishId.current = null;
    } catch (error) {
      const code = error instanceof ApiError ? error.detail.code : undefined;
      setFinishError(code === "no_study_part" ? "Choose a part of the video first." : "We could not make your summary. Please try again.");
    } finally {
      setFinishing(false);
    }
  }

  // Choosing a part starts it from its first sentence, so there is no separate "play part" button.
  async function changePart(key: string) {
    const part = parts?.find((item) => partKey(item) === key);
    if (part && await openPart(part)) {
      seek(part.start_ms);
      player.play();
    }
  }

  async function studyNext(part: SummaryPart) {
    if (await openPart(part)) {
      setSummary(null);
      seek(part.start_ms);
    }
  }

  async function openPart(part: SummaryPart): Promise<boolean> {
    if (regionSaving) return false;
    setRegionSaving(true);
    setRegionError(null);
    try {
      const view = await playback.saveStudyRegion(libraryItemId, part.start_segment_id, part.end_segment_id);
      queryClient.setQueryData<VideoWorkspaceView>(workspaceQueryKey(libraryItemId), view);
      return true;
    } catch (error) {
      setRegionError(regionErrorMessage(error));
      return false;
    } finally {
      setRegionSaving(false);
    }
  }

  // No region yet: open the AI part holding the saved position, once per visit. The learner can move to another part.
  const autoOpened = useRef(false);
  const autoPartKey = useRef<string | null>(null);
  useEffect(() => {
    if (autoOpened.current || !workspaceQuery.isSuccess || !parts || region) return;
    autoOpened.current = true;
    const part = partAt(parts, workspace?.position_ms);
    if (part) {
      autoPartKey.current = `${part.start_segment_id}-${part.end_segment_id}`;
      void openPart(part);
    }
    // openPart only reads state that is settled when this runs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceQuery.isSuccess, parts, region, workspace?.position_ms]);
  const currentPart = region && parts
    ? parts.find(part => part.start_segment_id === region.start_segment_id && part.end_segment_id === region.end_segment_id)
    : undefined;
  const nextPart = partAfter(parts ?? [], region);

  // Asking again for the same part re-admits a failed, retryable preparation on the server.
  async function retryPreparation() {
    if (!region || regionSaving) return;
    setRegionSaving(true);
    setRegionError(null);
    try {
      const view = await playback.saveStudyRegion(libraryItemId, region.start_segment_id, region.end_segment_id);
      queryClient.setQueryData<VideoWorkspaceView>(workspaceQueryKey(libraryItemId), view);
    } catch (error) {
      setRegionError(regionErrorMessage(error));
    } finally {
      setRegionSaving(false);
    }
  }

  function handleLookup(segment: TranscriptSegmentView, span: CodePointSpan) {
    pause();
    window.getSelection()?.removeAllRanges();
    setLookupFor({ segment, span });
    record(() => playback.recordLookup(libraryItemId, { id: crypto.randomUUID(), segment_id: segment.segment_id, span }));
  }

  // M1 S4: the practice log is best effort. A failed report never interrupts practice.
  function record(send: () => Promise<void>) {
    void Promise.resolve().then(send).catch(() => {});
  }

  function recordDictation(check: DictationCheck) {
    record(() => playback.recordDictation(libraryItemId, { id: crypto.randomUUID(), ...check }));
  }

  function handleOccurrenceTap(segment: TranscriptSegmentView, learningObjectIds: string[]) {
    if (learningObjectIds.length === 0) return;
    const occurrences = segment.learning_objects.filter(item => learningObjectIds.includes(item.learning_object_id));
    const grammar = occurrences.find(item => item.grammar_key);
    const vocabulary = occurrences.filter(item => !item.grammar_key);
    if (grammar && vocabulary.length === 0) {
      const selected = grammar ?? occurrences[0];
      if (selected) handleGrammar(segment, { start: selected.start_codepoint, end: selected.end_codepoint }, "selection");
      return;
    }
    learningObjectIds = vocabulary.map(item => item.learning_object_id);
    if (!learningObjectIds.length) return;
    pause();
    if (learningObjectIds.length === 1) {
      setConceptFor({ segment, learningObjectId: learningObjectIds[0] });
      return;
    }
    setConceptFor({ segment, learningObjectId: learningObjectIds.join("|") });
  }

  function handleGrammar(segment: TranscriptSegmentView, span: CodePointSpan, scope: GrammarScope) {
    pause();
    window.getSelection()?.removeAllRanges();
    setLookupFor(null);
    setConceptFor(null);
    setGrammarFor({ segment, span, scope });
  }

  return (
    <section className="stack watch-screen">
        <div className="page-head">
          <Link className="dl-icon-btn" to="/home" aria-label={t("Back home")} title={t("Back home")}><Icon name="back" /></Link>
          <h1>{video ? video.title : <T>Watch</T>}</h1>
        </div>

      <div className="watch-layout">
      <div className="watch-left stack">
        {playableQuery.isLoading ? <p role="status"><T>Loading video…</T></p> : null}
        {playableQuery.isError ? (
          <div className="card error-card" role="alert">
            <p><T>We could not load this video.</T></p>
            <button type="button" className="dl-btn dl-btn--secondary" onClick={() => playableQuery.refetch()}>
              <T>Retry video</T>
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

        {resume.offeredAt !== null ? (
          <div className="resume-note row between" role="status">
            <span><T v1={formatClock(resume.offeredAt)}>{"You were at {v1}"}</T></span>
            <span className="row">
              <button type="button" className="dl-btn dl-btn--secondary dl-btn--sm" onClick={resume.acceptOffer}>
                <T v1={formatClock(resume.offeredAt)}>{"Continue {v1}"}</T>
              </button>
              <button type="button" className="dl-btn dl-btn--plain dl-btn--sm" onClick={resume.declineOffer}>
                <T>Stay here</T>
              </button>
            </span>
          </div>
        ) : null}

        {resumedAt !== null ? (
          <div className="resume-note row between" role="status">
            <span><T v1={formatClock(resumedAt)}>{"Continuing from {v1}"}</T></span>
            <button
              type="button"
              className="dl-btn dl-btn--plain dl-btn--sm"
              onClick={() => {
                clearResumed();
                seek(0);
              }}
            >
              <T>Start over</T>
            </button>
          </div>
        ) : null}

        {transcript ? <>
            <div className="region-bar" aria-label={t("Study part")}>
              {region ? (
                <PartsBar
                  parts={parts ?? []}
                  current={currentPart}
                  region={region}
                  busy={regionSaving}
                  finishing={finishing}
                  onChange={(key) => void changePart(key)}
                  onFinish={() => void finishSession()}
                  note={<PreparationNote preparation={region.preparation} busy={regionSaving} onRetry={retryPreparation} />}
                />
              ) : partsQuery.isFetching || regionSaving ? (
                <span role="status"><T>Splitting the video into parts…</T></span>
              ) : partsQuery.isError ? (
                <>
                  <span role="status"><T>We could not split this video into parts.</T></span>
                  <button type="button" className="dl-btn dl-btn--plain dl-btn--sm" onClick={() => void partsQuery.refetch()}>
                    <T>Try again</T>
                  </button>
                </>
              ) : null}
            </div>
            {regionError ? (
              <p className="region-error" role="alert">
                {regionError}
              </p>
            ) : null}
            {finishError ? (
              <p className="region-error" role="alert">
                {finishError}
              </p>
            ) : null}
        </> : null}

        {agentHold && !player.playing ? <button type="button" className="dl-btn dl-btn--secondary" onClick={() => { player.play(); setAgentHold(false); }}><T>Resume video</T></button> : null}
      </div>
      <div className="watch-right stack">
        <SegmentedControl label={t("Workspace tools")} value={tab} onChange={selectTab} idPrefix="mode"
          panelId={value => value === "watch" ? "transcript-panel" : "mode-panel"}
          items={TABS.map(item => ({ value: item.id, label: t(item.label),
            icon: <Icon name={item.id === "watch" ? "subtitles" : item.id === "dictation" ? "dictation" : item.id === "shadowing" ? "mic" : "questions"} /> }))} />
        {tab !== "watch" ? <div id="mode-panel" role="tabpanel" aria-labelledby={`mode-${tab}`} className="mode-panel">
          {tab === "dictation" && transcript ? (
            <DictationPanel
              key={`dictation-${toolKey}`}
              segments={practiceSegments}
              languageCode={transcript.language_code}
              unspaced={unspaced}
              startIndex={startAt(practiceSegments)}
              player={player}
              onChecked={recordDictation}
            />
          ) : tab === "shadowing" && transcript ? (
            <ShadowingPanel
              key={`shadowing-${toolKey}`}
              libraryItemId={libraryItemId}
              segments={shadowable}
              languageCode={transcript.language_code}
              startIndex={startAt(shadowable)}
              player={player}
            />
          ) : tab === "questions" && transcript ? (
            <QuestionsPanel
              libraryItemId={libraryItemId}
              regionKey={`${toolKey}-${region?.preparation?.status ?? ""}-${region?.preparation?.questions_status ?? ""}`}
              segments={toolSource}
              languageCode={transcript.language_code}
              onPlaySentence={(segment) => player.playClip(segment.start_ms, segment.end_ms)}
            />
          ) : (
            <p role="status"><T>Loading transcript…</T></p>
          )}
        </div> : null}
        <div id="transcript-panel" role="tabpanel" aria-labelledby="mode-watch" className="watch-transcript stack" hidden={tab !== "watch"}>
        {transcriptQuery.isLoading ? <p role="status"><T>Loading transcript…</T></p> : null}
        {transcriptQuery.isError ? (
          <div className="card error-card" role="alert">
            <p><T>The transcript could not be loaded.</T></p>
            <button type="button" className="dl-btn dl-btn--secondary" onClick={() => transcriptQuery.refetch()}>
              <T>Retry transcript</T>
            </button>
          </div>
        ) : null}

        {transcript ? (
          <>
            <div
              className="transcript-scroll"
              ref={transcriptScrollRef}
              role="region"
              aria-label={t("Transcript")}
              onWheel={handleSuspension}
              onTouchMove={handleSuspension}
            >
              {transcript.segments.map((segment) => (
                <TranscriptRow
                  key={segment.segment_id}
                  segment={segment}
                  active={activeSegment?.segment_id === segment.segment_id}
                  inRegion={inRegion.has(segment.segment_id)}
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
                  onGrammar={(span) => handleGrammar(segment, span ?? { start: 0, end: [...segment.text].length }, span ? "selection" : "sentence")}
                />
              ))}
            </div>
            {summary ? (
              <SessionSummaryCard
                summary={nextPart ? { ...summary, next_part: nextPart } : summary}
                busy={regionSaving}
                onStudyNext={(part) => void studyNext(part)}
                onClose={() => setSummary(null)}
              />
            ) : null}

            <div className="row between">
              <span className="row">
                {transcript.segments.some((s) => s.translation) ? (
                  <label className="toggle">
                    <input
                      type="checkbox"
                      checked={showTranslation}
                      onChange={(e) => setShowTranslation(e.target.checked)}
                    />
                    <T>Translation</T>
                  </label>
                ) : null}
                {transcript.segments.some((s) => s.romanizations.length > 0) ? (
                  <label className="toggle">
                    <input
                      type="checkbox"
                      checked={showRomanization}
                      onChange={(e) => setShowRomanization(e.target.checked)}
                    />
                    <T>Romanization</T>
                  </label>
                ) : null}
              </span>
              {!following ? (
                <button type="button" className="dl-btn dl-btn--plain dl-btn--sm" onClick={restoreFollow}>
                  <T>Follow playback</T>
                </button>
              ) : null}
            </div>

          </>
        ) : null}
        </div>
      </div>
      </div>
      {agentPanel?.host ? createPortal(<VideoAgentPanel
        key={region && `${region.start_segment_id}-${region.end_segment_id}` !== autoPartKey.current
          ? `${libraryItemId}:${region.start_segment_id}-${region.end_segment_id}` : `${libraryItemId}:no-part`}
        watching={watching} onPractice={openPractice} onPhaseChange={agentPanel.onPhaseChange}
      />, agentPanel.host) : null}


      {conceptFor ? (
        <ConceptSheet
          libraryItemId={libraryItemId}
          learningObjectId={conceptFor.learningObjectId}
          onClose={() => setConceptFor(null)}
        />
      ) : null}

      {grammarFor ? <GrammarSheet
        key={`${grammarFor.segment.segment_id}:${grammarFor.span.start}:${grammarFor.span.end}:${grammarFor.scope}`}
        libraryItemId={libraryItemId} segmentId={grammarFor.segment.segment_id} span={grammarFor.span}
        initialScope={grammarFor.scope} supportLanguage={transcript?.translation_language_code ?? "vi"}
        onClose={() => setGrammarFor(null)}
      /> : null}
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

// Readiness of the part's words and questions. Watching, Dictation and Shadowing never wait for it.
// The video's parts as a strip sized by length, the current part's details, and its actions.
function PartsBar({ parts, current, region, busy, finishing, onChange, onFinish, note }: {
  parts: VideoPart[];
  current: VideoPart | undefined;
  region: { start_ms: number; end_ms: number; segment_count: number };
  busy: boolean;
  finishing: boolean;
  onChange: (key: string) => void;
  onFinish: () => void;
  note: React.ReactNode;
}) {
  const t = useT();
  const index = current ? parts.findIndex((part) => partKey(part) === partKey(current)) : -1;
  const step = (offset: number) => {
    const next = parts[index + offset];
    if (next) onChange(partKey(next));
  };
  return <div className="parts-bar">
    {parts.length > 1 ? <>
      <div className="parts-bar__head">
        <span className="parts-bar__label"><T>Study part</T></span>
        {index >= 0 ? <span className="parts-bar__count">{t("Part {n} of {total}", { n: index + 1, total: parts.length })}</span> : null}
      </div>
      <div className="parts-strip" role="group" aria-label={t("Change part")}>
        {parts.map((part, position) => {
          const on = index === position;
          return <button key={partKey(part)} type="button" className="parts-strip__part" aria-pressed={on} disabled={busy}
            style={{ flexGrow: Math.max(1, part.end_ms - part.start_ms) }}
            aria-label={t("Part {n}: {title} ({time})", { n: position + 1, title: part.title ?? t("Study part"), time: formatClock(part.start_ms) })}
            title={`${formatClock(part.start_ms)}${part.title ? ` · ${part.title}` : ""}`}
            onClick={() => { if (!on) onChange(partKey(part)); }}>{position + 1}</button>;
        })}
      </div>
    </> : null}
    <div className="parts-bar__current">
      {parts.length > 1 ? <button type="button" className="parts-bar__nav" aria-label={t("Previous part")} disabled={busy || index <= 0} onClick={() => step(-1)}>‹</button> : null}
      <span className="parts-bar__info">
        <strong>{current?.title ?? <T>Study part</T>}</strong>
        <small>{formatClock(region.start_ms)}–{formatClock(region.end_ms)} ·{" "}
          <T n={region.segment_count}>{region.segment_count === 1 ? "{n} sentence" : "{n} sentences"}</T>{note}</small>
      </span>
      {parts.length > 1 ? <button type="button" className="parts-bar__nav" aria-label={t("Next part")} disabled={busy || index < 0 || index >= parts.length - 1} onClick={() => step(1)}>›</button> : null}
      <span className="parts-bar__actions">
        <button type="button" className="dl-btn dl-btn--primary dl-btn--sm" onClick={onFinish} disabled={finishing}>
          {finishing ? <T>Summarizing…</T> : <T>Finish</T>}
        </button>
      </span>
    </div>
  </div>;
}

function PreparationNote({
  preparation,
  busy,
  onRetry,
}: {
  preparation: RegionPreparationView | null;
  busy: boolean;
  onRetry: () => void;
}) {
  if (!preparation) return null;
  const retry = (
    <button type="button" className="dl-btn dl-btn--plain dl-btn--sm" onClick={onRetry} disabled={busy}>
      <T>Try again</T>
    </button>
  );
  switch (preparation.status) {
    case "pending":
    case "processing":
      return <span className="preparation-note muted" role="status"> <T>· Preparing words for this part…</T></span>;
    case "ready":
      return <span className="preparation-note" role="status"> <T>· Words ready</T></span>;
    case "no_content":
      return <span className="preparation-note muted" role="status"> <T>· No new words to learn here</T></span>;
    case "budget_exhausted":
      return (
        <span className="preparation-note muted" role="status">
          {" "}
          <T>· You have prepared many parts today. You can still watch and practise</T>
          {preparation.reset_at ? `; more parts after ${new Date(preparation.reset_at).toLocaleTimeString()}` : ""}.
        </span>
      );
    case "failed":
      return (
        <span className="preparation-note muted" role="status">
          {" "}
          <T>· We could not prepare words for this part.</T>{preparation.retryable ? " " : ""}
          {preparation.retryable ? retry : null}
        </span>
      );
    case "unavailable":
      return (
        <span className="preparation-note muted" role="status">
          {" "}
          <T>· Word preparation is unavailable right now.</T> {retry}
        </span>
      );
    case "busy":
      return (
        <span className="preparation-note muted" role="status">
          {" "}
          <T>· Many parts are being prepared right now. You can still watch and practise.</T> {retry}
        </span>
      );
    default:
      return null;
  }
}

function contextStart(raw: string | null): number | null {
  const value = raw === null ? Number.NaN : Number(raw);
  return Number.isSafeInteger(value) && value >= 0 ? value : null;
}

function regionErrorMessage(error: unknown): string {
  const code = error instanceof ApiError ? error.detail.code : undefined;
  if (code === "region_invalid") return "That part is too long. Choose up to 40 sentences (about 5 minutes).";
  if (code === "region_unavailable") return "The transcript has changed. Reload the page and choose the part again.";
  return tr("We could not save your part. Please try again.");
}

function TranscriptRow({
  segment,
  active,
  inRegion,
  showTranslation,
  showRomanization,
  registerRef,
  unspaced,
  onTap,
  onOccurrenceTap,
  onLookup,
  onGrammar,
}: {
  segment: TranscriptSegmentView;
  active: boolean;
  inRegion: boolean;
  showTranslation: boolean;
  showRomanization: boolean;
  registerRef: (node: HTMLDivElement | null) => void;
  unspaced: boolean;
  onTap: () => void;
  onOccurrenceTap: (learningObjectIds: string[]) => void;
  onLookup: (span: CodePointSpan) => void;
  onGrammar: (span: CodePointSpan | null) => void;
}) {
  const t = useT();
  const textRef = useRef<HTMLDivElement | null>(null);
  // A text selection inside this sentence is looked up instead of seeking the video.
  function lookupSelection(): boolean {
    const span = textRef.current ? selectionSpan(textRef.current) : null;
    if (span) onLookup(span);
    return span !== null;
  }
  const romanization = showRomanization && segment.romanizations.length > 0 ? segment.romanizations[0].text : null;
  const translation = showTranslation && segment.translation ? segment.translation.text : null;
  const className = ["transcript-row", active ? "active" : "", inRegion ? "in-region" : ""]
    .filter(Boolean)
    .join(" ");
  return (
    <div
      ref={registerRef}
      className={className}
      data-in-region={inRegion ? "true" : undefined}
      onClick={() => {
        if (!lookupSelection()) onTap();
      }}
      role="group"
    >
      <button type="button" className="dl-icon-btn sentence-analysis" aria-label={t("Analyse sentence")} title={t("Analyse sentence")}
        onMouseDown={event => event.preventDefault()}
        onClick={event => { event.stopPropagation(); onGrammar(textRef.current ? selectionSpan(textRef.current) : null); }}><Icon name="analyze" /></button>
      <div ref={textRef} role="button" tabIndex={0} aria-label={segment.text}
        onKeyDown={event => { if (event.target === event.currentTarget && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); onTap(); } }}>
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
