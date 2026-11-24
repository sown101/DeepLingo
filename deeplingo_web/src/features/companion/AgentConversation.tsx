import { lazy, Suspense, useCallback, useState, type ReactNode } from "react";
import type { CompanionPhase } from "./CompanionConversation";
import type { CompanionEntry, PracticeSuggestion } from "./companionModels";
import type { WatchingVideo } from "./RealtimeScreen";
import type { AgentVoicePhase } from "./AgentVoiceStage";
import { T } from "../../i18n/i18n";

const RealtimeScreen = lazy(() => import("./RealtimeScreen").then(module => ({ default: module.RealtimeScreen })));
const CompanionConversation = lazy(() => import("./CompanionConversation").then(module => ({ default: module.CompanionConversation })));

// One entry for embedded Tata: live first, a typed chat after a live error (spoken turns are live only).
export function AgentConversation({ entry, item, watching, onPractice, onLeave, onPhaseChange, onMicError, readyActions, topicId, onTopicChange }: {
  entry: CompanionEntry; item: string | null; watching?: WatchingVideo;
  onPractice?: (suggestion: PracticeSuggestion) => void; onLeave?: () => void;
  onPhaseChange?: (phase: CompanionPhase) => void; onMicError?: (blocked: boolean) => void; readyActions?: ReactNode;
  topicId?: string; onTopicChange?: (topicId: string) => void;
}) {
  // "fallback": Live failed, the same consented conversation goes on typed (as on the Agent screen);
  // "text": the learner chose a text-only chat (PRD FR-3.2, 2026-11-23).
  const [typedChat, setTypedChat] = useState<"fallback" | "text" | null>(null);
  const [phase, setPhase] = useState<AgentVoicePhase>("idle");
  const notify = useCallback((next: AgentVoicePhase) => {
    setPhase(next);
    onPhaseChange?.(next === "idle" ? "ready" : next === "connecting" ? "starting"
      : next === "live" ? "recording" : next === "ended" ? "finished" : "failed");
  }, [onPhaseChange]);
  if (typedChat) return <Suspense fallback={<p role="status"><T>Loading your conversation…</T></p>}>
    <CompanionConversation embedded entry={entry} item={item} onPractice={onPractice}
      preferText={typedChat === "text"} onLeave={onLeave} onPhaseChange={onPhaseChange} watching={watching} topicId={topicId} />
  </Suspense>;
  return <>
    {phase === "idle" && readyActions ? <div className="ag-idle-bar">{readyActions}</div> : null}
    <Suspense fallback={<p role="status"><T>Loading your conversation…</T></p>}>
      <RealtimeScreen compact context={{ entry, item, topicId }} watching={watching} onPhaseChange={notify} onMicError={onMicError} onTopicChange={onTopicChange}
        onFallback={() => setTypedChat("fallback")} />
    </Suspense>
  </>;
}
