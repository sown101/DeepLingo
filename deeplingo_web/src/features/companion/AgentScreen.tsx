import { lazy, Suspense } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { RouteContentLoading } from "../../app/RouteSuspense";
import { T, useT } from "../../i18n/i18n";
import "./agent.css";

const CompanionScreen = lazy(() => import("./CompanionScreen").then(module => ({ default: module.CompanionScreen })));
const RealtimeScreen = lazy(() => import("./RealtimeScreen").then(module => ({ default: module.RealtimeScreen })));
const JamScreen = lazy(() => import("../speaking/JamScreen").then(module => ({ default: module.JamScreen })));
const AgentNotebookTopics = lazy(() => import("./AgentNotebookTopics").then(module => ({ default: module.AgentNotebookTopics })));

export function AgentScreen() {
  const t = useT();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const mode = params.get("mode") ?? "voice";
  const topicPicker = ["topic", "roleplay"].includes(params.get("practice") ?? "");
  const jam = params.get("practice") === "jam";
  function path(practice: string) {
    const next = new URLSearchParams(params);
    next.set("mode", "voice");
    next.set("practice", practice);
    if (practice === "roleplay") {
      next.set("entry", "home");
      next.delete("item");
      next.delete("scope");
    }
    return `/agent?${next}`;
  }
  const item = params.get("entry") === "video" ? params.get("item") : null;
  return <section className="agent-screen agent-focus">
    <h1 className="sr-only"><T>Agent</T></h1>
    <header className="agent-focus-top">
      <div className="agent-focus-toolbar">
        <Link className="dl-icon-btn" to={item ? `/library/videos/${encodeURIComponent(item)}/watch` : "/home"} aria-label={t("Back home")} title={t("Back home")}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.4 5 5 6.4l5.6 5.6L5 17.6 6.4 19l5.6-5.6 5.6 5.6 1.4-1.4-5.6-5.6L19 6.4 17.6 5 12 10.6z" /></svg>
        </Link>
        <Link className="dl-icon-btn agent-profile-link" to="/account" aria-label={t("What the agent knows about you")} title={t("What the agent knows about you")}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-8 9v-2a8 8 0 0 1 16 0v2Z" /></svg>
        </Link>
      </div>
      <nav className="agent-practice-modes" aria-label={t("Agent modes")}>
        <Link aria-current={!topicPicker && !jam ? "page" : undefined} to={path("free")} onClick={event => { if (!topicPicker && !jam && mode === "voice") event.preventDefault(); }}><T>Free conversation</T></Link>
        <Link aria-current={jam ? "page" : undefined} to={path("jam")} onClick={event => { if (jam) event.preventDefault(); }}><T>Speak for one minute</T></Link>
        <Link aria-current={topicPicker ? "page" : undefined} to={path("roleplay")} onClick={event => { if (topicPicker && mode === "voice") event.preventDefault(); }}><T>Roleplay</T></Link>
      </nav>
      <p className="agent-privacy"><svg viewBox="0 0 24 24" aria-hidden="true"><path fillRule="evenodd" d="M7 10V8a5 5 0 0 1 10 0v2h1a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1zm2 0h6V8a3 3 0 0 0-6 0z" /></svg><T>Audio recordings are not stored.</T></p>
    </header>
    <Suspense fallback={<RouteContentLoading />}>
      {params.get("practice") === "organise" ? <AgentNotebookTopics initialConceptId={params.get("word") ?? ""} onBack={() => navigate(path("free"))} /> : jam ? <JamScreen /> : mode === "voice" ? <RealtimeScreen key={params.toString()} fullPage topicPicker={topicPicker} /> : <CompanionScreen />}
    </Suspense>
  </section>;
}
