import type { CSSProperties } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { T, useT } from "../../i18n/i18n";
import { localDay } from "../plan/planModels";
import type { ActivityCalendar } from "../progress/progressApi";
import type { MyWord } from "../words/wordsModels";

export const HEATMAP_DAYS = 91;
const WEEKS = 13;

/** Weeks of Monday-to-Sunday days, the last one holding today; days after today are left out. */
function heatmapWeeks(today: Date, calendar: ActivityCalendar) {
  const monday = new Date(today);
  monday.setHours(12, 0, 0, 0);
  monday.setDate(monday.getDate() - (monday.getDay() + 6) % 7 - (WEEKS - 1) * 7);
  const end = localDay(today);
  return Array.from({ length: WEEKS }, (_, week) => Array.from({ length: 7 }, (_, day) => {
    const date = new Date(monday);
    date.setDate(date.getDate() + week * 7 + day);
    const key = localDay(date);
    return key > end ? null : { key, attempts: calendar.days.find(item => item.date === key)?.attempts ?? 0 };
  }));
}

function level(attempts: number, peak: number) {
  return attempts === 0 ? 0 : Math.min(4, Math.ceil(attempts / peak * 4));
}

/** Saved words whose review time has come, longest overdue first. */
export function dueWords(words: MyWord[], now: Date) {
  return words
    .filter(word => word.saved && word.status === "active" && word.nextReviewAt !== null && new Date(word.nextReviewAt) <= now)
    .sort((a, b) => a.nextReviewAt!.localeCompare(b.nextReviewAt!));
}

export function ActivityHeatmap({ calendar }: { calendar: ActivityCalendar }) {
  const t = useT();
  const weeks = heatmapWeeks(new Date(), calendar);
  const cells = weeks.flat().filter(cell => cell !== null);
  const peak = Math.max(1, ...cells.map(cell => cell.attempts));
  const total = cells.reduce((sum, cell) => sum + cell.attempts, 0);
  return <div className="home-heatmap" role="img" aria-label={t("{n} practice attempts in the last 13 weeks", { n: total })}>
    {weeks.map((week, index) => <div className="home-heatmap-week" key={index} style={{ "--week": index } as CSSProperties}>
      {week.map((cell, day) => cell
        ? <span key={cell.key} className={`home-heatmap-cell level-${level(cell.attempts, peak)}`} title={`${cell.key}: ${cell.attempts}`} />
        : <span key={day} className="home-heatmap-cell empty" />)}
    </div>)}
  </div>;
}

export function HomeEvidence({ calendar, calendarFailed, retryCalendar, languageCode }: {
  calendar?: ActivityCalendar; calendarFailed: boolean; retryCalendar: () => void; languageCode: string;
}) {
  const { words } = useContainer();
  const t = useT();
  const wordQuery = useQuery({
    queryKey: ["home", "words", languageCode], queryFn: () => words.list(languageCode), retry: false,
  });
  const due = dueWords(wordQuery.data?.words ?? [], new Date());

  return <div className="home-evidence">
    <section className="dl-card home-evidence-card" aria-label={t("Activity")}>
      <div className="home-card-heading"><h2><T>Activity</T></h2></div>
      {calendarFailed ? <div className="home-secondary-state"><p><T>Your activity could not be loaded.</T></p><button type="button" className="dl-btn dl-btn--plain dl-btn--sm" onClick={retryCalendar}><T>Retry</T></button></div>
        : !calendar ? <div className="home-skeleton home-skeleton-chart" aria-label={t("Loading activity…")} />
        : <ActivityHeatmap calendar={calendar} />}
    </section>
    <section className="dl-card home-evidence-card" aria-label={t("About to forget")}>
      <div className="home-card-heading"><h2><T>About to forget</T></h2></div>
      {wordQuery.isPending ? <div className="home-skeleton home-skeleton-chart" aria-label={t("Loading words…")} />
        : wordQuery.isError ? <div className="home-secondary-state"><p><T>Your words could not be loaded.</T></p><button type="button" className="dl-btn dl-btn--plain dl-btn--sm" onClick={() => void wordQuery.refetch()}><T>Retry</T></button></div>
        : due.length ? <>
          <p className="home-due-count"><T n={due.length}>{"{n} words to review today"}</T></p>
          <div className="home-word-chips">{due.slice(0, 3).map(word => <span key={word.conceptId} className="dl-chip dl-chip--todo" lang={word.languageCode}>{word.text}</span>)}</div>
          <Link className="dl-btn dl-btn--primary home-due-action" to="/review/quick"><T>Review now</T></Link>
        </> : <p className="home-evidence-note"><T>Nothing to review today.</T></p>}
    </section>
  </div>;
}
