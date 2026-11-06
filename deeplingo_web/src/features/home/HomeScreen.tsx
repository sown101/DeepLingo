import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useContainer } from "../../app/container";
import { localDay, planItemPath, type PlanItem } from "../plan/planModels";
import { T, useT } from "../../i18n/i18n";
import { HomeEvidence } from "./HomeEvidence";
import type { ActivityCalendar } from "../progress/progressApi";
import "./home.css";
import { Mascot } from "../../design/Mascot";
import { VideoLibrary } from "../library/VideoLibrary";

// Suggestions come from the server; navigation starts only when the learner chooses.
export function HomeScreen() {
  const { plan, progress } = useContainer();
  const t = useT();
  const day = localDay();
  const planQuery = useQuery({ queryKey: ["home", "plan", day], queryFn: () => plan.today(day), retry: false });
  // Secondary: its failure never blocks the suggestions.
  const calendarQuery = useQuery({
    queryKey: ["home", "activity-calendar"],
    queryFn: () => progress.loadActivityCalendar(35),
    retry: false,
  });
  const hour = new Date().getHours();

  return (
    <section className="home-screen" aria-busy={planQuery.isPending}>
      <header className="home-head">
        <div className="home-head-text">
          <span className="home-date">{new Intl.DateTimeFormat(t("en-US"), { weekday: "long", day: "numeric", month: "long" }).format(new Date())}</span>
          <h1 aria-label={t("Home")}>{t(hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening")}</h1>
        </div>

      </header>

      {planQuery.isPending ? <HomeLoading /> : null}
      {planQuery.isError ? (
        <div className="home-error" role="alert">
          <p><T>Your suggestions could not be loaded.</T></p>
          <button type="button" className="dl-btn dl-btn--sm" onClick={() => void planQuery.refetch()}><T>Retry suggestions</T></button>
        </div>
      ) : null}
      {planQuery.data ? <Suggestions items={planQuery.data.items} calendar={calendarQuery.data} calendarFailed={calendarQuery.isError} retryCalendar={() => void calendarQuery.refetch()} languageCode={planQuery.data.language_code} /> : null}
      {/* The Library screen was folded into Home: the learner's videos and the link form live here. */}
      <VideoLibrary />
    </section>
  );
}

function HomeLoading() {
  return <div role="status">
    <span className="sr-only"><T>Preparing your suggestions…</T></span>
    <div className="home-loading" aria-hidden="true">
      <div className="dl-card home-featured">
        <div className="home-featured-row"><div className="dl-skel home-hero-mascot home-loading-avatar" />
          <div className="home-loading-copy"><div className="dl-skel" /><div className="dl-skel" /><div className="dl-skel" /></div>
        </div>
        <div className="dl-skel home-loading-button" />
      </div>
      <div className="home-evidence">
        {[0, 1].map(index => <div className="dl-card home-loading-evidence" key={index}>
          <div className="dl-skel" /><div className="dl-skel" /><div className="dl-skel" />
        </div>)}
      </div>
      <div className="dl-skel home-loading-heading" />
      <div className="home-loading-suggestions">{[0, 1, 2].map(index => <div className="dl-card dl-card--compact home-loading-suggestion" key={index}>
        <div className="dl-skel home-thumbnail" /><div className="home-loading-copy"><div className="dl-skel" /><div className="dl-skel" /></div>
      </div>)}</div>
    </div>
  </div>;
}

function labelOf(item: PlanItem): string {
  switch (item.kind) {
    case "review": return "Review";
    case "conversation": return item.companion_entry === "home" ? "Talk about a topic" : "Talk with your companion";
    case "video_practice": return "Watch a video";
    case "my_words": return "My words";
    case "add_video": return "Add a video";
  }
}

function Suggestions({ items, calendar, calendarFailed, retryCalendar, languageCode }: { items: PlanItem[]; calendar?: ActivityCalendar; calendarFailed: boolean; retryCalendar: () => void; languageCode: string }) {
  const { plan } = useContainer();
  const t = useT();
  const navigate = useNavigate();
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const visible = items.filter((item) => item.status === "open" && !hidden.has(item.id));
  const featured = visible.find((item) => item.kind === "video_practice");
  const evidence = <HomeEvidence calendar={calendar} calendarFailed={calendarFailed} retryCalendar={retryCalendar} languageCode={languageCode} />;
  if (visible.length === 0) return <>
    <section className="dl-card home-empty"><Mascot state="listen" /><h2><T>You are all set for today.</T></h2></section>
    {evidence}
  </>;

  async function start(item: PlanItem) {
    setBusy(true);
    try {
      await plan.accept(item.id);
    } catch {
      // Recording the choice is secondary: the learner goes on either way.
    }
    navigate(planItemPath(item));
  }

  async function later(item: PlanItem) {
    setBusy(true);
    try {
      await plan.dismiss(item.id);
      setHidden((current) => new Set(current).add(item.id));
    } catch {
      // Keep it on screen; the learner can try again.
    } finally {
      setBusy(false);
    }
  }

  function dismiss(item: PlanItem) {
    return <button type="button" className="home-dismiss" disabled={busy}
      aria-label={`${t("Not today")}: ${t(labelOf(item))}`} title={t("Not today")} onClick={() => void later(item)}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><path d="m8 8 8 8m0-8-8 8" /></svg>
    </button>;
  }

  const suggestions = visible.filter(item => item !== featured);
  return <ul className="home-dashboard" aria-label={t("Suggestions for today")}>
    {featured ? <li className="dl-card home-featured">
      <div className="home-featured-row">
        <Mascot className="home-hero-mascot" />
        <div className="home-card-text">
          <span className="dl-card__eyebrow"><T>Resume watching</T></span>
          <h2 className="dl-card__title">{featured.video_title || t(labelOf(featured))}</h2>
          <span className="dl-card__meta">{t("About {n} min", { n: featured.minutes })}</span>
          <span className="sr-only" id={`home-reason-${featured.id}`}><span>{featured.video_title ? t(labelOf(featured)) : ""}</span> {featured.reason}</span>
        </div>
      </div>
      <button type="button" className="dl-btn dl-btn--primary dl-btn--lg home-resume" disabled={busy}
        aria-label={`${t("Start")}: ${t(labelOf(featured))}`} aria-describedby={`home-reason-${featured.id}`}
        onClick={() => void start(featured)}><T>Resume this video</T></button>
      {dismiss(featured)}
    </li> : null}
    <li role="presentation" className="home-context">{evidence}</li>
    {suggestions.length ? <li role="presentation" className="home-suggestions-heading"><h2><T>Suggested for you</T></h2></li> : null}
    {suggestions.map(item => <li key={item.id} className="dl-card dl-card--compact home-suggestion">
      <button type="button" className="home-suggestion-open" disabled={busy}
        aria-label={`${t("Start")}: ${t(labelOf(item))}`} aria-describedby={`home-reason-${item.id}`}
        onClick={() => void start(item)}>
        <span className="home-thumbnail"><HomeIcon kind={item.kind} /></span>
        <span className="home-card-text"><strong>{item.video_title || t(labelOf(item))}</strong>
          <span className="dl-card__meta">{t("About {n} min", { n: item.minutes })}</span>
        </span>
      </button>
      <span id={`home-reason-${item.id}`} className="sr-only" lang="vi">{item.reason}</span>
      {dismiss(item)}
    </li>)}
  </ul>;
}

function HomeIcon({ kind }: { kind: PlanItem["kind"] }) {
  const path = kind === "video_practice" ? "M8 5v14l11-7z" : kind === "review" ? "M5 4h14v16H5zM9 8h6M9 12h6M9 16h3" : kind === "conversation" ? "M4 4h16v12H9l-5 4zM8 9h8M8 12h5" : kind === "add_video" ? "M12 5v14M5 12h14" : "M5 4h14v16H5zM8 8h8M8 12h8";
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true"><path d={path} /></svg>;
}
