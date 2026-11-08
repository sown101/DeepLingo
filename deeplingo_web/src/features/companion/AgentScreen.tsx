import { lazy, Suspense } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { RouteContentLoading } from "../../app/RouteSuspense";
import { T, useT } from "../../i18n/i18n";
import "./agent.css";

const CompanionScreen = lazy(() => import("./CompanionScreen").then(module => ({ default: module.CompanionScreen })));
const RealtimeScreen = lazy(() => import("./RealtimeScreen").then(module => ({ default: module.RealtimeScreen })));
const JamScreen = lazy(() => import("../speaking/JamScreen").then(module => ({ default: module.JamScreen })));

export function AgentScreen() {
  const t = useT();
  const [params] = useSearchParams();
  const mode = params.get("mode") ?? "voice";
  const topicPicker = ["topic", "roleplay"].includes(params.get("practice") ?? "");
  const jam = params.get("practice") === "jam";
  const item = params.get("entry") === "video" ? params.get("item") : null;
  return <section className="agent-screen agent-focus">
    <h1 className="sr-only"><T>Agent</T></h1>
    <header className="agent-focus-top">
      <div className="agent-focus-toolbar">
        <Link className="dl-icon-btn" to={item ? `/library/videos/${encodeURIComponent(item)}/watch` : "/home"} aria-label={t("Back home")} title={t("Back home")}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.4 5 5 6.4l5.6 5.6L5 17.6 6.4 19l5.6-5.6 5.6 5.6 1.4-1.4-5.6-5.6L19 6.4 17.6 5 12 10.6z" /></svg>
        </Link>
      </div>
    </header>
    <Suspense fallback={<RouteContentLoading />}>
      {jam ? <JamScreen /> : mode === "voice" ? <RealtimeScreen key={params.toString()} fullPage topicPicker={topicPicker} /> : <CompanionScreen />}
    </Suspense>
  </section>;
}
