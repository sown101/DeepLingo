import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useContainer } from "../../app/container";
import { localDay, planItemPath, type PlanItem, type YesterdaySpeaking } from "../plan/planModels";
import { T, useT, type Translate } from "../../i18n/i18n";
import { ReadAloud } from "./ReadAloud";

// FR-4.2: Home is led by the agent. It greets, offers the few suggestions the server chose for
// today and shows the streak small. It never opens a screen until the learner presses Start.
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
  const streak = calendarQuery.data?.current_streak_days;
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning — ready for a few minutes?" : hour < 18 ? "Good afternoon — ready for a few minutes?" : "Good evening — ready for a few minutes?";

  return (
    <section className="stack home-screen">
      <div className="page-head home-head">
        <div className="stack tight">
          <h1><T>Home</T></h1>
          <p className="home-greeting" lang={planQuery.data ? "vi" : undefined}>
            {planQuery.data ? planQuery.data.intro : t(greeting)}
          </p>
          <ReadAloud text={planQuery.data ? planQuery.data.intro : t(greeting)}
            lang={planQuery.data || t(greeting) !== greeting ? "vi" : "en"} />
          {streak !== undefined ? (
            <span className="muted small"><T n={streak}>{"{n}-day streak"}</T></span>
          ) : null}
        </div>
      </div>

      {planQuery.data?.yesterday ? <YesterdayLine yesterday={planQuery.data.yesterday} /> : null}

      {planQuery.isPending ? <p role="status"><T>Preparing your suggestions…</T></p> : null}
      {planQuery.isError ? (
        <div className="card error-card" role="alert">
          <p><T>Your suggestions could not be loaded.</T></p>
          <button type="button" className="btn secondary" onClick={() => void planQuery.refetch()}><T>Retry suggestions</T></button>
        </div>
      ) : null}
      {planQuery.data ? <Suggestions items={planQuery.data.items} /> : null}
    </section>
  );
}

function yesterdaySentence(t: Translate, y: YesterdaySpeaking): string {
  const sessions = y.sessions === 1 ? "session" : "sessions";
  const minutes = y.minutes === 1 ? "minute" : "minutes";
  return t(`Yesterday you spoke in {n} ${sessions} for {m} ${minutes}.`, { n: y.sessions, m: y.minutes });
}

// FR-3.10: the "end of day" greeting the next day: counts and the learner's own word names only.
function YesterdayLine({ yesterday }: { yesterday: YesterdaySpeaking }) {
  const t = useT();
  return (
    <section className="stack tight" aria-label={t("Yesterday")}>
      <p>{yesterdaySentence(t, yesterday)}</p>
      {yesterday.reuse_words.length > 0 ? <p className="muted">{t("Words to use again: {words}", { words: yesterday.reuse_words.join(", ") })}</p> : null}
    </section>
  );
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

function Suggestions({ items }: { items: PlanItem[] }) {
  const { plan } = useContainer();
  const t = useT();
  const navigate = useNavigate();
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const visible = items.filter((item) => item.status === "open" && !hidden.has(item.id));
  if (visible.length === 0) return <p className="muted"><T>You are all set for today.</T></p>;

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

  return (
    <ul className="plan-items" aria-label={t("Suggestions for today")}>
      {visible.map((item) => (
        <li key={item.id} className="plan-item card">
          <div className="plan-item-body">
            <strong>{t(labelOf(item))}</strong>
            <span className="muted small">
              {t("About {n} min", { n: item.minutes })}{item.video_title ? ` · ${item.video_title}` : ""}
            </span>
            <span className="plan-reason" lang="vi">{item.reason}</span>
          </div>
          <div className="plan-item-actions">
            <button type="button" className="btn small" disabled={busy} aria-label={`${t("Start")}: ${t(labelOf(item))}`}
              onClick={() => void start(item)}><T>Start</T></button>
            <button type="button" className="btn ghost small" disabled={busy} aria-label={`${t("Not today")}: ${t(labelOf(item))}`}
              onClick={() => void later(item)}><T>Not today</T></button>
          </div>
        </li>
      ))}
    </ul>
  );
}
