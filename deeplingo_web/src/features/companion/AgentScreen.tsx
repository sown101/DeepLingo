import { lazy, Suspense } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { RouteContentLoading } from "../../app/RouteSuspense";

const CompanionScreen = lazy(() => import("./CompanionScreen").then(module => ({ default: module.CompanionScreen })));
const RealtimeScreen = lazy(() => import("./RealtimeScreen").then(module => ({ default: module.RealtimeScreen })));
const SpeakingPracticeScreen = lazy(() => import("./SpeakingPracticeScreen").then(module => ({ default: module.SpeakingPracticeScreen })));

export function AgentScreen() {
  const [params] = useSearchParams();
  const mode = params.get("mode") ?? "conversation";
  function path(nextMode: string) {
    const next = new URLSearchParams(params);
    next.set("mode", nextMode);
    return `/agent?${next}`;
  }
  return <section className="stack agent-screen">
    <h1>Agent</h1>
    <nav className="row" aria-label="Agent modes">
      {[["conversation", "Conversation"], ["voice", "Live voice"], ["words", "Choose words"]].map(([value, label]) =>
        <Link key={value} className="btn secondary" aria-current={mode === value ? "page" : undefined} to={path(value)}>{label}</Link>)}
    </nav>
    <Suspense fallback={<RouteContentLoading />}>
      {mode === "words" ? <SpeakingPracticeScreen /> : mode === "voice" ? <RealtimeScreen key={params.toString()} /> : <CompanionScreen />}
    </Suspense>
    <div className="row"><Link to="/speaking/jam">Speak for one minute</Link><Link to="/companion/memory">Companion memory</Link></div>
  </section>;
}
