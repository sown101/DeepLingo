import { lazy, Suspense, useCallback, useState, type ReactNode } from "react";
import type { CompanionEntry, PracticeSuggestion } from "./companionModels";
import type { CompanionPhase, WatchingVideo } from "./RealtimeScreen";
import { T } from "../../i18n/i18n";

const RealtimeScreen = lazy(() => import("./RealtimeScreen").then(module => ({ default: module.RealtimeScreen })));

// Embedded Tata (the panel and the video page): the same Tata screen as the Agent page, in its narrow form.
export function AgentConversation({ entry, item, watching, onPractice, onPhaseChange, onMicError, readyActions, topicId, onTopicChange }: {
  entry: CompanionEntry; item: string | null; watching?: WatchingVideo;
  onPractice?: (suggestion: PracticeSuggestion) => void;
  onPhaseChange?: (phase: CompanionPhase) => void; onMicError?: (blocked: boolean) => void; readyActions?: ReactNode;
  topicId?: string; onTopicChange?: (topicId: string) => void;
}) {
  const [phase, setPhase] = useState<CompanionPhase>("ready");
  const notify = useCallback((next: CompanionPhase) => {
    setPhase(next);
    onPhaseChange?.(next);
  }, [onPhaseChange]);
  return <>
    {phase === "ready" ? readyActions : null}
    <Suspense fallback={<p role="status"><T>Loading your conversation…</T></p>}>
      <RealtimeScreen compact context={{ entry, item, topicId }} watching={watching} onPhaseChange={notify} onMicError={onMicError}
        onTopicChange={onTopicChange} onPractice={onPractice} />
    </Suspense>
  </>;
}
