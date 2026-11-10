import { useState, type PointerEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { T, useT } from "../../i18n/i18n";
import { localDay } from "../plan/planModels";
import { activityFacts, CALENDAR_DAYS, DueChart, dueByDay, HeatmapLegend, YearHeatmap } from "./activityCharts";
import type { ActivityCalendar, PronunciationDay } from "./progressApi";
import "../home/home.css";
import "./progress.css";

// Stages are ordered, so they share one hue from light to dark.
const STAGES = [
  { label: "New", test: (rung: number) => rung === 0 },
  { label: "Recognised", test: (rung: number) => rung === 1 || rung === 2 },
  { label: "Used with support", test: (rung: number) => rung === 3 },
  { label: "Used independently", test: (rung: number) => rung >= 4 },
];

const PERIODS = [
  { label: "1 month", days: 30, weeks: 5 },
  { label: "3 months", days: 91, weeks: 13 },
  { label: "1 year", days: 365, weeks: 53 },
];
const BAR_DAYS = 30;

export function ProgressScreen() {
  const t = useT();
  const { onboarding, progress, words } = useContainer();
  const [period, setPeriod] = useState(PERIODS[2]);
  const profile = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile() });
  const language = profile.data?.learning_language ?? "";
  const calendar = useQuery({ queryKey: ["progress", "calendar", CALENDAR_DAYS], queryFn: () => progress.loadActivityCalendar(CALENDAR_DAYS), retry: false });
  const saved = useQuery({ queryKey: ["progress", "words", language], queryFn: () => words.list(language), enabled: !!language, retry: false });
  const speech = useQuery({ queryKey: ["progress", "pronunciation", language], queryFn: () => progress.loadPronunciation(language), enabled: !!language, retry: false });
  const mine = saved.data?.words.filter(word => word.saved) ?? [];
  const facts = calendar.data ? activityFacts(calendar.data, period.days) : null;
  const stages = STAGES.map(stage => ({ label: stage.label, count: mine.filter(word => stage.test(word.rung)).length }));

  return <section className="home-screen progress-screen">
    <div className="progress-top">
      <h1><T>Progress</T></h1>
      <div className="progress-periods" role="group" aria-label={t("Period")}>
        {PERIODS.map(item => <button key={item.label} type="button" aria-pressed={item === period} onClick={() => setPeriod(item)}>{t(item.label)}</button>)}
      </div>
    </div>

    <div className="progress-stats dl-stagger">
      <Stat label={t("Current streak")} value={facts?.current} unit={t("days")} note={t("Practise today to keep it going")} highlight />
      <Stat label={t("Longest streak")} value={facts?.longest} unit={t("days")} note={t("in this period")} />
      <Stat label={t("Days practised")} value={facts?.share} unit="%" note={facts ? t("{n} of {total} days", { n: facts.activeDays, total: facts.days }) : ""} />
      <Stat label={t("Average")} value={facts?.average} unit={t("attempts a day")} note={t("on the days you practised")} />
    </div>

    <section className="dl-card progress-card" aria-label={t("Activity")}>
      <div className="progress-card__head">
        <h2><T>Activity</T></h2>
        {facts ? <span>{t("{n} attempts on {days} days", { n: facts.total, days: facts.activeDays })}</span> : null}
      </div>
      {calendar.data ? <>
        <YearHeatmap key={period.weeks} calendar={calendar.data} maxWeeks={period.weeks} large />
        <div className="progress-legend"><HeatmapLegend /></div>
      </> : calendar.isError ? <p role="alert"><T>Your activity could not be loaded.</T></p> : null}
    </section>

    <div className="progress-grid dl-stagger">
      <section className="dl-card progress-card" aria-label={t("Attempts per day")}>
        <div className="progress-card__head"><h2><T>Attempts per day</T></h2><span>{t("Last {n} days", { n: BAR_DAYS })}</span></div>
        {calendar.data ? <DailyBars calendar={calendar.data} /> : null}
      </section>
      <section className="dl-card progress-card" aria-label={t("Words to review")}>
        <div className="progress-card__head"><h2><T>Words to review</T></h2><Link to="/review/quick"><T>Review now</T> ›</Link></div>
        {saved.isError ? <p role="alert"><T>Your words could not be loaded.</T></p> : saved.data ? <DueChart days={dueByDay(saved.data.words)} /> : null}
      </section>

      <section className="dl-card progress-card" aria-label={t("Words")}>
        <div className="progress-card__head"><h2><T>Words</T></h2><Link to="/words/lists"><T>Notebook</T> ›</Link></div>
        {saved.isError ? <p role="alert"><T>Your words could not be loaded.</T></p> : <>
          <p className="progress-total">{mine.length} <span><T>saved words</T></span></p>
          <div className="progress-stack" aria-hidden="true">
            {stages.map((stage, index) => stage.count ? <i key={stage.label} className={`progress-stage-${index}`} style={{ flexGrow: stage.count }} title={`${t(stage.label)}: ${stage.count}`} /> : null)}
          </div>
          <ul className="progress-stages">
            {stages.map((stage, index) => <li key={stage.label}><i className={`progress-stage-${index}`} aria-hidden="true" /><span>{t(stage.label)}</span><strong>{stage.count}</strong></li>)}
          </ul>
        </>}
      </section>
      <section className="dl-card progress-card" aria-label={t("Pronunciation")}>
        <div className="progress-card__head"><h2><T>Pronunciation</T></h2><span><T>score by day</T></span></div>
        {speech.isError ? <p role="alert"><T>Your pronunciation results could not be loaded.</T></p>
          : speech.data && speech.data.days.length === 0 ? <p className="progress-muted"><T>Speak with Tata to see your pronunciation here.</T></p>
          : speech.data ? <>
            <PronunciationLead days={speech.data.days} />
            <PronunciationChart days={speech.data.days} />
            {speech.data.weak_words.length ? <div className="progress-weak">
              <h3><T>Words to practise</T></h3>
              <div className="progress-chips">{speech.data.weak_words.map(word => <span key={word} lang={language}>{word}</span>)}</div>
            </div> : null}
          </> : null}
      </section>
    </div>
  </section>;
}

function Stat({ label, value, unit, note, highlight = false }: { label: string; value?: number; unit: string; note: string; highlight?: boolean }) {
  return <div className={`dl-card progress-stat${highlight ? " progress-stat--hi" : ""}`}>
    <small>{label}</small>
    <strong>{value ?? "–"}<span>{unit}</span></strong>
    <em>{note}</em>
  </div>;
}

/** Attempts on each of the last 30 days, with the average of the days practised. */
function DailyBars({ calendar }: { calendar: ActivityCalendar }) {
  const t = useT();
  const attempts = new Map(calendar.days.map(day => [day.date, day.attempts]));
  const days = Array.from({ length: BAR_DAYS }, (_, index) => {
    const date = new Date();
    date.setHours(12, 0, 0, 0);
    date.setDate(date.getDate() - (BAR_DAYS - 1 - index));
    return { key: localDay(date), attempts: attempts.get(localDay(date)) ?? 0 };
  });
  const peak = Math.max(1, ...days.map(day => day.attempts));
  const practised = days.filter(day => day.attempts);
  const average = practised.length ? practised.reduce((sum, day) => sum + day.attempts, 0) / practised.length : 0;
  return <>
    <div className="progress-bars" role="img" aria-label={t("Attempts on each of the last {n} days", { n: BAR_DAYS })}>
      {days.map((day, index) => <i key={day.key} className={day.attempts ? index === BAR_DAYS - 1 ? "today" : undefined : "zero"}
        style={{ height: `${Math.max(2, day.attempts / peak * 100)}%` }} title={`${day.key}: ${day.attempts}`} />)}
      {average ? <span className="progress-bars__avg" style={{ bottom: `${average / peak * 100}%` }}><em>{t("Avg {n}", { n: Math.round(average) })}</em></span> : null}
    </div>
    <div className="progress-axis" aria-hidden="true"><span>{`${days[0].key.slice(8)}/${days[0].key.slice(5, 7)}`}</span><span>{t("Today")}</span></div>
  </>;
}

const average = (items: PronunciationDay[]) => items.reduce((sum, day) => sum + day.pronunciation, 0) / items.length;

/** The latest score and how the last 7 days compare with the 7 before them, when both have scores. */
function PronunciationLead({ days }: { days: PronunciationDay[] }) {
  const t = useT();
  const latest = days[days.length - 1];
  const since = (back: number) => { const date = new Date(); date.setDate(date.getDate() - back); return localDay(date); };
  const thisWeek = days.filter(day => day.date > since(7));
  const lastWeek = days.filter(day => day.date > since(14) && day.date <= since(7));
  const change = thisWeek.length && lastWeek.length ? Math.round(average(thisWeek) - average(lastWeek)) : null;
  return <p className="progress-lead">
    <strong>{Math.round(latest.pronunciation)}</strong>
    <span>{latest.date === localDay() ? t("today") : t("on {date}", { date: shortDate(latest.date) })}
      {change !== null ? <> · {t(change >= 0 ? "+{n} on the week before" : "{n} on the week before", { n: change })}</> : null}</span>
  </p>;
}

const shortDate = (date: string) => `${date.slice(8)}/${date.slice(5, 7)}`;

/** One 0-100 series by day: a line with the latest day marked, and the values on hover. */
function PronunciationChart({ days }: { days: PronunciationDay[] }) {
  const t = useT();
  const [active, setActive] = useState<number | null>(null);
  const x = (index: number) => days.length === 1 ? 50 : index / (days.length - 1) * 100;
  const shown = active ?? days.length - 1;
  const day = days[shown];
  function track(event: PointerEvent<HTMLDivElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const ratio = box.width ? Math.min(1, Math.max(0, (event.clientX - box.left) / box.width)) : 0;
    setActive(Math.round(ratio * (days.length - 1)));
  }
  const at = (left: number, top?: number): { left: string; top?: string } => ({ left: `${left}%`, ...(top === undefined ? {} : { top: `${top}%` }) });
  const tip: ReactNode = active === null ? null : <div className={`progress-tip${x(shown) > 60 ? " progress-tip--left" : ""}`} style={at(x(shown))}>
    <strong>{shortDate(day.date)}</strong>
    <span>{t("Pronunciation")} <b>{Math.round(day.pronunciation)}</b></span>
    <span>{t("Accuracy")} <b>{Math.round(day.accuracy)}</b></span>
    <span>{t("Fluency")} <b>{Math.round(day.fluency)}</b></span>
  </div>;
  return <div className="progress-chart">
    <div className="progress-plot" aria-hidden="true" onPointerMove={track} onPointerLeave={() => setActive(null)}>
      {[100, 50, 0].map(value => <span key={value} className="progress-gridline" style={{ top: `${100 - value}%` }}><em>{value}</em></span>)}
      <svg viewBox="0 0 100 100" preserveAspectRatio="none">
        <polyline points={days.map((item, index) => `${x(index)},${100 - item.pronunciation}`).join(" ")} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      </svg>
      {active === null ? null : <i className="progress-crosshair" style={at(x(shown))} />}
      <i className="progress-dot" style={at(x(shown), 100 - day.pronunciation)} />
      {tip}
    </div>
    <div className="progress-axis" aria-hidden="true"><span>{shortDate(days[0].date)}</span>{days.length > 1 ? <span>{shortDate(days[days.length - 1].date)}</span> : null}</div>
    <div className="sr-only"><table>
      <caption>{t("Pronunciation scores by day")}</caption>
      <thead><tr><th>{t("Date")}</th><th>{t("Pronunciation")}</th><th>{t("Accuracy")}</th><th>{t("Fluency")}</th></tr></thead>
      <tbody>{days.map(item => <tr key={item.date}><td>{item.date}</td><td>{Math.round(item.pronunciation)}</td><td>{Math.round(item.accuracy)}</td><td>{Math.round(item.fluency)}</td></tr>)}</tbody>
    </table></div>
  </div>;
}
