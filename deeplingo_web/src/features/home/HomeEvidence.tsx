import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { T, useT } from "../../i18n/i18n";
import { localDay } from "../plan/planModels";
import type { ActivityCalendar } from "../progress/progressApi";

export function HomeEvidence({ calendar, calendarFailed, retryCalendar, languageCode }: {
  calendar?: ActivityCalendar; calendarFailed: boolean; retryCalendar: () => void; languageCode: string;
}) {
  const { words } = useContainer();
  const t = useT();
  const wordQuery = useQuery({
    queryKey: ["home", "words", languageCode], queryFn: () => words.list(languageCode), retry: false,
  });
  const activeWords = wordQuery.data?.words.filter(word => word.saved && word.status === "active").slice(0, 3) ?? [];
  const monday = new Date();
  monday.setHours(12, 0, 0, 0);
  monday.setDate(monday.getDate() - (monday.getDay() + 6) % 7);
  const days = Array.from({ length: 7 }, (_, index) => {
    const date = new Date(monday);
    date.setDate(date.getDate() + index);
    return { date, attempts: calendar?.days.find(day => day.date === localDay(date))?.attempts ?? 0 };
  });
  const peak = Math.max(1, ...days.map(day => day.attempts));

  return <div className="home-evidence">
    <section className="dl-card home-evidence-card" aria-label={t("This week")}>
      <div className="home-card-heading"><h2><T>This week</T></h2><span><T>Practice attempts per day</T></span></div>
      {calendarFailed ? <div className="home-secondary-state"><p><T>Your activity could not be loaded.</T></p><button type="button" className="btn ghost small" onClick={retryCalendar}><T>Retry</T></button></div>
        : !calendar ? <div className="home-skeleton home-skeleton-chart" aria-label={t("Loading activity…")} />
        : <>
          <div className="home-week" role="img" aria-label={days.map(day => `${day.date.toLocaleDateString(t("en-US"), { weekday: "long" })}: ${day.attempts}`).join(", ")}>
            {days.map(({ date, attempts }) => <span key={localDay(date)} className={attempts >= peak / 2 ? "home-week-bar active" : "home-week-bar"} style={{ height: `${Math.max(4, attempts / peak * 48)}px` }} />)}
          </div>
          <div className="home-week-days" aria-hidden="true">{days.map(({ date }) => <span key={localDay(date)}>{date.toLocaleDateString(t("en-US"), { weekday: t("en-US") === "vi-VN" ? "narrow" : "short" })}</span>)}</div>
          <p className="home-evidence-note"><T n={days.reduce((sum, day) => sum + day.attempts, 0)}>{"{n} practice attempts this week."}</T></p>
        </>}
    </section>
    <section className="dl-card home-evidence-card" aria-label={t("Words in practice")}>
      <div className="home-card-heading"><h2><T>Words in practice</T></h2><Link to="/words"><T>Tap to open notebook</T></Link></div>
      {wordQuery.isPending ? <div className="home-skeleton home-skeleton-chart" aria-label={t("Loading words…")} />
        : wordQuery.isError ? <div className="home-secondary-state"><p><T>Your words could not be loaded.</T></p><button type="button" className="btn ghost small" onClick={() => void wordQuery.refetch()}><T>Retry</T></button></div>
        : activeWords.length ? <>
          <div className="home-word-chips">{activeWords.map(word => {
            const state = word.rung >= 4 ? "independent" : word.rung === 3 ? "assisted" : "todo";
            const label = state === "independent" ? t("Used independently") : state === "assisted" ? t("Used with support") : t("Not yet used");
            return <Link to="/words" key={word.conceptId} className={`dl-chip dl-chip--${state}`} lang={word.languageCode} aria-label={`${word.text} — ${label}`}>{word.text}</Link>;
          })}</div>
          <p className="home-word-legend"><span><T>Used independently</T></span><span><T>Used with support</T></span><span><T>Not yet used</T></span></p>
        </> : <p className="home-evidence-note"><T>Save words from a video to practise them here.</T></p>}
    </section>
  </div>;
}
