import type { CSSProperties } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { Mascot } from "../../design/Mascot";
import { T, useT } from "../../i18n/i18n";
import { localDay } from "../plan/planModels";
import type { ActivityCalendar } from "../progress/progressApi";
import type { MyWord } from "../words/wordsModels";

export const HEATMAP_DAYS = 91;
const WEEKS = 13;
const DUE_SHOWN = 4;
const DAY_MS = 86_400_000;

type Cell = { key: string; date: Date; attempts: number } | null;

/** Weeks of Monday-to-Sunday days, the last one holding today; days after today are left out. */
function heatmapWeeks(today: Date, calendar: ActivityCalendar): Cell[][] {
  const monday = new Date(today);
  monday.setHours(12, 0, 0, 0);
  monday.setDate(monday.getDate() - (monday.getDay() + 6) % 7 - (WEEKS - 1) * 7);
  const end = localDay(today);
  return Array.from({ length: WEEKS }, (_, week) => Array.from({ length: 7 }, (_, day) => {
    const date = new Date(monday);
    date.setDate(date.getDate() + week * 7 + day);
    const key = localDay(date);
    return key > end ? null : { key, date, attempts: calendar.days.find(item => item.date === key)?.attempts ?? 0 };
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
  const month = new Intl.DateTimeFormat(t("en-US"), { month: "short" });
  // A month's name sits over the week holding its first day; the first week is named only when the
  // next month starts at least three weeks later, so two names never touch.
  const starts = weeks.map(week => week.find(cell => cell?.date.getDate() === 1) ?? null);
  const months = weeks.map((week, index) => {
    const first = starts[index] ?? (index === 0 && !starts.slice(1, 3).some(Boolean) ? week[0] : null);
    return first ? month.format(first.date) : "";
  });
  return <div className="home-heatmap-wrap">
    <div className="home-heatmap-months" aria-hidden="true">{months.map((name, index) => <span key={index}>{name}</span>)}</div>
    <div className="home-heatmap-days" aria-hidden="true"><span>{t("Mon")}</span><span>{t("Wed")}</span><span>{t("Fri")}</span></div>
    <div className="home-heatmap" role="img" aria-label={t("{n} practice attempts in the last 13 weeks", { n: total })}>
      {weeks.map((week, index) => <div className="home-heatmap-week" key={index} style={{ "--week": index } as CSSProperties}>
        {week.map((cell, day) => cell
          ? <span key={cell.key} className={`home-heatmap-cell level-${level(cell.attempts, peak)}`} title={`${cell.key}: ${cell.attempts}`} />
          : <span key={day} className="home-heatmap-cell empty" />)}
      </div>)}
    </div>
    <div className="home-heatmap-legend" aria-hidden="true">
      <span>{t("Less")}</span>{[0, 1, 2, 3, 4].map(n => <i key={n} className={`home-heatmap-cell level-${n}`} />)}<span>{t("More")}</span>
    </div>
  </div>;
}

function ActivityStats({ calendar }: { calendar: ActivityCalendar }) {
  const total = calendar.days.reduce((sum, day) => sum + day.attempts, 0);
  const stat = (value: number, label: string) => <div><b>{value}</b><span><T>{label}</T></span></div>;
  return <div className="home-activity-stats">
    {stat(calendar.current_streak_days, "Day streak")}
    {stat(calendar.active_days, "Practice days")}
    {stat(total, "Attempts")}
  </div>;
}

function overdue(word: MyWord, now: Date) {
  const days = Math.floor((now.getTime() - new Date(word.nextReviewAt!).getTime()) / DAY_MS);
  return days < 1 ? <T>Due today</T> : <T n={days}>{"{n} days overdue"}</T>;
}

export function HomeEvidence({ calendar, calendarFailed, retryCalendar, languageCode }: {
  calendar?: ActivityCalendar; calendarFailed: boolean; retryCalendar: () => void; languageCode: string;
}) {
  const { words } = useContainer();
  const t = useT();
  const wordQuery = useQuery({
    queryKey: ["home", "words", languageCode], queryFn: () => words.list(languageCode), retry: false,
  });
  const now = new Date();
  const due = dueWords(wordQuery.data?.words ?? [], now);

  return <div className="home-evidence">
    <section className="dl-card home-evidence-card home-activity" aria-label={t("Activity")}>
      <div className="home-card-heading"><h2><T>Activity</T></h2><span><T>Last 13 weeks</T></span></div>
      {calendarFailed ? <div className="home-secondary-state"><p><T>Your activity could not be loaded.</T></p><button type="button" className="btn ghost small" onClick={retryCalendar}><T>Retry</T></button></div>
        : !calendar ? <div className="home-skeleton home-skeleton-chart" aria-label={t("Loading activity…")} />
        : <><ActivityStats calendar={calendar} /><ActivityHeatmap calendar={calendar} /></>}
    </section>
    <section className="dl-card home-evidence-card home-due" aria-label={t("About to forget")}>
      <div className="home-card-heading"><h2><T>About to forget</T></h2><Link to="/words/lists"><T>Notebook</T></Link></div>
      {wordQuery.isPending ? <div className="home-skeleton home-skeleton-chart" aria-label={t("Loading words…")} />
        : wordQuery.isError ? <div className="home-secondary-state"><p><T>Your words could not be loaded.</T></p><button type="button" className="btn ghost small" onClick={() => void wordQuery.refetch()}><T>Retry</T></button></div>
        : due.length ? <>
          <p className="home-due-count"><b>{due.length}</b><span><T n={due.length}>{"{n} words to review today"}</T></span></p>
          <ul className="home-due-list">
            {due.slice(0, DUE_SHOWN).map(word => <li key={word.conceptId}>
              <span className="home-due-word"><strong lang={word.languageCode}>{word.text}</strong>{word.reading ? <small>{word.reading}</small> : null}</span>
              {word.gloss ? <span className="home-due-gloss">{word.gloss.split(";")[0]}</span> : null}
              <em>{overdue(word, now)}</em>
            </li>)}
          </ul>
          {due.length > DUE_SHOWN ? <p className="home-due-more"><T n={due.length - DUE_SHOWN}>{"and {n} more"}</T></p> : null}
          <Link className="dl-btn dl-btn--primary home-due-action" to="/review/quick"><T>Review now</T></Link>
        </> : <div className="home-due-empty">
          <Mascot state="happy" />
          <p className="home-evidence-note"><T>Nothing to review today.</T></p>
          <p className="home-secondary-state"><T>Words you save come back here when it is time to review them.</T></p>
        </div>}
    </section>
  </div>;
}
