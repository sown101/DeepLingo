import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import type { CompanionPhase } from "./CompanionConversation";
import { AgentConversation } from "./AgentConversation";
import { T, useT } from "../../i18n/i18n";
import { Mascot } from "../../design/Mascot";
import { lazy, Suspense } from "react";
const AgentNotebookTopics = lazy(() => import("./AgentNotebookTopics").then(module => ({ default: module.AgentNotebookTopics })));

export function AgentDock({ onClose, onVideoHost, videoPhase, topicSeed, onTopics }: { onClose: () => void; onVideoHost?: (host: HTMLDivElement | null) => void; videoPhase?: CompanionPhase; topicSeed?: string | null; onTopics?: (seed: string | null) => void }) {
  const t = useT();
  const location = useLocation();
  const [conversationPhase, setPhase] = useState<CompanionPhase>("ready");
  const [micBlocked, setMicBlocked] = useState(false);
  const watching = /^\/library\/videos\/[0-9a-f-]{36}\/watch\/?$/i.test(location.pathname);
  const phase = topicSeed != null ? "ready" : watching ? videoPhase ?? "ready" : conversationPhase;
  const status = micBlocked ? "Microphone unavailable" : phase === "recording" ? "Listening…" : phase === "thinking" ? "Answering…" : phase === "starting" ? "Starting the conversation…" : phase === "finished" ? "Conversation ended" : phase === "failed" ? "Unavailable" : "Ready";
  const item = location.pathname.match(/^\/library\/videos\/([0-9a-f-]{36})(?:\/|$)/i)?.[1] ?? null;
  const entry = item ? "video" : location.pathname.startsWith("/review") ? "review" : "home";
  const params = new URLSearchParams({ entry });
  if (item) params.set("item", item);
  if (topicSeed != null) { params.set("practice", "organise"); if (topicSeed) params.set("word", topicSeed); }
  return <aside id="agent-panel" className="agent-panel" role="dialog" aria-label={t("Agent conversation")}>
    <div className="dl-sheet__grip" aria-hidden="true" />
    <header className="ag-head">
      <span className="agent-face" data-state={phase === "recording" ? "listening" : "idle"}><Mascot state={phase === "recording" ? "listen" : phase === "thinking" ? "speak" : "idle"} className="dl-dock-mascot" /></span>
      <div className="ag-heading"><strong>Tata</strong><span className={micBlocked ? "ag-alert-text" : undefined} role={micBlocked ? "alert" : undefined}>
        {micBlocked ? <svg className="ag-alert" viewBox="0 0 24 24" aria-hidden="true"><path fillRule="evenodd" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-1 5h2v7h-2zm0 9h2v2h-2z" /></svg> : null}{t(status)}</span></div>
      <Link to={`/agent?${params}`} className="dl-icon-btn" aria-label={t("Open full conversation")} title={t("Open full conversation")}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4h6v2H7.4l3.3 3.3-1.4 1.4L6 7.4V10H4zm16 0v6h-2V7.4l-3.3 3.3-1.4-1.4L16.6 6H14V4zM4 20v-6h2v2.6l3.3-3.3 1.4 1.4L7.4 18H10v2zm16 0h-6v-2h2.6l-3.3-3.3 1.4-1.4 3.3 3.3V14h2z" /></svg>
      </Link>
      <button type="button" className="dl-icon-btn" onClick={onClose} autoFocus aria-label={t("Close agent")} title={t("Close agent")}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.4 8.6 12 14.2l5.6-5.6 1.4 1.4-7 7-7-7z" /></svg>
      </button>
    </header>
    {topicSeed != null ? <Suspense fallback={<p role="status"><T>Loading saved words…</T></p>}><AgentNotebookTopics initialConceptId={topicSeed} onBack={() => onTopics?.(null)} /></Suspense> : watching ? <div className="agent-video-host" ref={onVideoHost} /> : <AgentConversation entry={entry} item={item} onLeave={onClose} onPhaseChange={setPhase} onMicError={setMicBlocked} readyActions={<>
      <button type="button" className="dl-chip dl-chip--neutral" onClick={() => onTopics?.("")}><T>Organise saved words</T></button>
      <Link className="dl-chip dl-chip--neutral" to="/review/quick"><svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 3h11a2 2 0 0 1 2 2v11h-2V5H8zM5.5 7h9A2.5 2.5 0 0 1 17 9.5v9a2.5 2.5 0 0 1-2.5 2.5h-9A2.5 2.5 0 0 1 3 18.5v-9A2.5 2.5 0 0 1 5.5 7z" /></svg><T>Review due words</T></Link>
    </>} />}
  </aside>;
}
