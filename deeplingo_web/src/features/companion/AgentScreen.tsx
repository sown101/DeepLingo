import { lazy, Suspense } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { RouteContentLoading } from "../../app/RouteSuspense";
import { T, useT } from "../../i18n/i18n";
import { AgentStudyRequests } from "./AgentStudyRequests";
import "./agent.css";

const RealtimeScreen = lazy(() => import("./RealtimeScreen").then(module => ({ default: module.RealtimeScreen })));

// One agent screen, the same Tata screen as the panels: live voice first; when the microphone or live voice is
// unavailable, the same screen goes on with typed turns through the text channel, with the same context.
export function AgentScreen() {
  const t = useT();
  const [params] = useSearchParams();
  const topicPicker = ["topic", "roleplay"].includes(params.get("practice") ?? "");
  const item = params.get("entry") === "video" ? params.get("item") : null;
  const back = item ? `/library/videos/${encodeURIComponent(item)}/watch` : "/home";
  return <section className="agent-screen agent-focus">
    <h1 className="sr-only"><T>Agent</T></h1>
    <header className="agent-focus-top">
      <div className="agent-focus-toolbar">
        <Link className="dl-icon-btn" to={back} aria-label={t("Back home")} title={t("Back home")}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18" /></svg>
        </Link>
        <AgentStudyRequests />
      </div>
    </header>
    <Suspense fallback={<RouteContentLoading />}>
      <RealtimeScreen key={params.toString()} fullPage topicPicker={topicPicker} />
    </Suspense>
  </section>;
}
