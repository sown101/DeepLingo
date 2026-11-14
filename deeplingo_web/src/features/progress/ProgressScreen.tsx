import { useState, type PointerEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { T, useT } from "../../i18n/i18n";
import { localDay } from "../plan/planModels";
import { activityFacts, HeatmapLegend, YearHeatmap } from "./activityCharts";
import type { ActivityCalendar, Deck, PronunciationDay } from "./progressApi";
import "../home/home.css";
import "./progress.css";

const PERIODS = [
  { label: "1 month", days: 30, weeks: 5 },
  { label: "3 months", days: 91, weeks: 13 },
  { label: "1 year", days: 365, weeks: 53 },
];
const BAR_DAYS = 30;
// Card states are ordered, so they share one hue from light to dark.
const STATES = [
  { key: "new", label: "New" },
  { key: "learning", label: "Learning" },
  { key: "review", label: "Review" },
  { key: "relearning", label: "Relearning" },
] as const;
const KIND_LABELS: Record<string, string> = {
  flashcard: "Flashcard", choice: "Choice", cloze: "Fill in the blank", listening: "Listening", dictation: "Dictation",
  pronunciation: "Pronunciation", shadowing: "Shadowing", writing: "Writing", grammar_exercise: "Grammar exercises",
  region_question: "Video questions", roleplay: "Role play",
};

/** The language's own name in the interface language, or its code when the browser does not know it. */
function languageName(code: string, locale: string): string {
  try { return new Intl.DisplayNames([locale], { type: "language" }).of(code) ?? code; } catch { return code; }
}

function sumDecks(decks: Deck[]) {
  const sum = { total: 0, due: 0, new: 0, learning: 0, review: 0, relearning: 0 };
  for (const deck of decks) for (const key of Object.keys(sum) as (keyof typeof sum)[]) sum[key] += deck[key];
  return sum;
}

export function ProgressScreen() {
  const t = useT();
  const { progress } = useContainer();
  const [period, setPeriod] = useState(PERIODS[2]);
  const [language, setLanguage] = useState<string | null>(null);
  const query = useQuery({ queryKey: ["progress", language ?? "all"], queryFn: () => progress.loadProgress(language ?? undefined), retry: false });
  const data = query.data;
  const languages = data?.languages ?? [];
  const facts = data ? activityFacts(data.calendar, period.days) : null;
  const cards = data ? sumDecks(data.cards) : null;
  const locale = t("en-US");

  return <section className="home-screen progress-screen">
    <div className="progress-top">
      <h1><T>Progress</T></h1>
      <div className="progress-periods" role="group" aria-label={t("Period")}>
        {PERIODS.map(item => <button key={item.label} type="button" aria-pressed={item === period} onClick={() => setPeriod(item)}>{t(item.label)}</button>)}
      </div>
    </div>
    {languages.length > 1 || language ? <div className="progress-periods progress-languages" role="group" aria-label={t("Language")}>
      <button type="button" aria-pressed={language === null} onClick={() => setLanguage(null)}>{t("All languages")}</button>
      {languages.map(code => <button key={code} type="button" aria-pressed={language === code} onClick={() => setLanguage(code)}>{languageName(code, locale)}</button>)}
    </div> : null}

    {query.isError ? <p role="alert"><T>Your progress could not be loaded.</T></p> : null}

    <div className="progress-stats dl-stagger">
      <Stat label={t("Current streak")} value={data?.streak.current} unit={t("days")} note={t("Practise today to keep it going")} highlight />
      <Stat label={t("Longest streak")} value={facts?.longest} unit={t("days")} note={t("in this period")} />
      <Stat label={t("Days practised")} value={facts?.share} unit="%" note={facts ? t("{n} of {total} days", { n: facts.activeDays, total: facts.days }) : ""} />
      <Stat label={t("Speaking time")} value={data?.speaking.minutes} unit={t("minutes")} note={data ? t("{n} speaking sessions", { n: data.speaking.sessions }) : ""} />
    </div>

    <section className="dl-card progress-card" aria-label={t("Activity")}>
      <div className="progress-card__head">
        <h2><T>Activity</T></h2>
        {facts ? <span>{t("{n} actions on {days} days", { n: facts.total, days: facts.activeDays })}</span> : null}
      </div>
      {data ? <>
        <YearHeatmap key={period.weeks} calendar={data.calendar} maxWeeks={period.weeks} large />
        <div className="progress-legend"><HeatmapLegend /></div>
      </> : null}
    </section>

    <section className="dl-card progress-card" aria-label={t("Actions per day")}>
      <div className="progress-card__head"><h2><T>Actions per day</T></h2><span>{t("Last {n} days", { n: BAR_DAYS })}</span></div>
      {data ? <DailyBars calendar={data.calendar} /> : null}
    </section>

    <div className="progress-grid dl-stagger">
      <section className="dl-card progress-card" aria-label={t("Cards")}>
        <div className="progress-card__head"><h2><T>Cards</T></h2><Link to="/review/quick"><T>Review now</T> ›</Link></div>
        {cards ? <>
          <p className="progress-total">{cards.total} <span><T>cards</T></span> · {cards.due} <span><T>due now</T></span></p>
          <div className="progress-stack" aria-hidden="true">
            {STATES.map((state, index) => cards[state.key] ? <i key={state.key} className={`progress-stage-${index}`} style={{ flexGrow: cards[state.key] }} title={`${t(state.label)}: ${cards[state.key]}`} /> : null)}
          </div>
          <ul className="progress-stages">
            {STATES.map((state, index) => <li key={state.key}><i className={`progress-stage-${index}`} aria-hidden="true" /><span>{t(state.label)}</span><strong>{cards[state.key]}</strong></li>)}
          </ul>
        </> : null}
      </section>
      <section className="dl-card progress-card" aria-label={t("Accuracy")}>
        <div className="progress-card__head"><h2><T>Accuracy</T></h2><span><T>by exercise</T></span></div>
        {data && data.accuracy.length === 0 ? <p className="progress-muted"><T>Do an exercise to see your accuracy here.</T></p> : null}
        <ul className="progress-stages progress-rows">
          {data?.accuracy.map(item => <li key={item.kind}><span>{t(KIND_LABELS[item.kind] ?? item.kind)}</span><em>{t("{correct} of {n}", { correct: item.correct, n: item.attempts })}</em><strong>{Math.round(item.accuracy)}%</strong></li>)}
        </ul>
      </section>
      <section className="dl-card progress-card" aria-label={t("Grammar")}>
        <div className="progress-card__head"><h2><T>Grammar</T></h2></div>
        {data ? <ul className="progress-stages progress-rows">
          <li><span><T>Points learned</T></span><em /><strong>{data.grammar.learned}</strong></li>
          <li><span><T>Points done correctly</T></span><em /><strong>{data.grammar.done_correctly}</strong></li>
        </ul> : null}
      </section>
      <section className="dl-card progress-card" aria-label={t("Video")}>
        <div className="progress-card__head"><h2><T>Video</T></h2></div>
        {data ? <p className="progress-total">{data.regions_completed} <span><T>study regions practised</T></span></p> : null}
      </section>
    </div>

    <section className="dl-card progress-card" aria-label={t("Pronunciation")}>
      <div className="progress-card__head"><h2><T>Pronunciation</T></h2><span><T>score by day</T></span></div>
      {data && data.pronunciation.length === 0 ? <p className="progress-muted"><T>Speak with Tata to see your pronunciation here.</T></p>
        : data ? <>
          <div className="progress-metrics"><ScoreChart days={data.pronunciation} label={t("Pronunciation score")} /></div>
          <div className="sr-only"><table>
            <caption>{t("Pronunciation scores by day")}</caption>
            <thead><tr><th>{t("Date")}</th><th>{t("Pronunciation score")}</th><th>{t("Attempts")}</th></tr></thead>
            <tbody>{data.pronunciation.map(item => <tr key={item.date}><td>{item.date}</td><td>{Math.round(item.score)}</td><td>{item.attempts}</td></tr>)}</tbody>
          </table></div>
        </> : null}
    </section>
  </section>;
}

function Stat({ label, value, unit, note, highlight = false }: { label: string; value?: number; unit: string; note: string; highlight?: boolean }) {
  return <div className={`dl-card progress-stat${highlight ? " progress-stat--hi" : ""}`}>
    <small>{label}</small>
    <strong>{value ?? "–"}<span>{unit}</span></strong>
    <em>{note}</em>
  </div>;
}

/** Actions on each of the last 30 days, with the average of the days practised. */
function DailyBars({ calendar }: { calendar: ActivityCalendar }) {
  const t = useT();
  const counts = new Map(calendar.days.map(day => [day.date, day.attempts]));
  const days = Array.from({ length: BAR_DAYS }, (_, index) => {
    const date = new Date();
    date.setHours(12, 0, 0, 0);
    date.setDate(date.getDate() - (BAR_DAYS - 1 - index));
    return { key: localDay(date), count: counts.get(localDay(date)) ?? 0 };
  });
  const peak = Math.max(1, ...days.map(day => day.count));
  const practised = days.filter(day => day.count);
  const average = practised.length ? practised.reduce((sum, day) => sum + day.count, 0) / practised.length : 0;
  return <>
    <div className="progress-bars" role="img" aria-label={t("Actions on each of the last {n} days", { n: BAR_DAYS })}>
      {days.map((day, index) => <i key={day.key} className={day.count ? index === BAR_DAYS - 1 ? "today" : undefined : "zero"}
        style={{ height: `${Math.max(2, day.count / peak * 100)}%` }} title={`${day.key}: ${day.count}`} />)}
      {average ? <span className="progress-bars__avg" style={{ bottom: `${average / peak * 100}%` }}><em>{t("Avg {n}", { n: Math.round(average) })}</em></span> : null}
    </div>
    <div className="progress-axis" aria-hidden="true"><span>{`${days[0].key.slice(8)}/${days[0].key.slice(5, 7)}`}</span><span>{t("Today")}</span></div>
  </>;
}

const shortDate = (date: string) => `${date.slice(8)}/${date.slice(5, 7)}`;
const mean = (items: { value: number }[]) => items.reduce((sum, item) => sum + item.value, 0) / items.length;

/** How the last 7 days compare with the 7 before them, when both have scores. */
function weekChange(points: { date: string; value: number }[]): number | null {
  const since = (back: number) => { const date = new Date(); date.setDate(date.getDate() - back); return localDay(date); };
  const thisWeek = points.filter(point => point.date > since(7));
  const lastWeek = points.filter(point => point.date > since(14) && point.date <= since(7));
  return thisWeek.length && lastWeek.length ? Math.round(mean(thisWeek) - mean(lastWeek)) : null;
}

/** The 0-100 pronunciation score by day: the latest value and its weekly change above a line, the day's value on hover. */
function ScoreChart({ days, label }: { days: PronunciationDay[]; label: string }) {
  const t = useT();
  const [active, setActive] = useState<number | null>(null);
  const points = days.map(day => ({ date: day.date, value: day.score }));
  const x = (index: number) => points.length === 1 ? 50 : index / (points.length - 1) * 100;
  const shown = active ?? points.length - 1;
  const current = points[shown];
  const latest = points[points.length - 1];
  const change = weekChange(points);
  function track(event: PointerEvent<HTMLDivElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const ratio = box.width ? Math.min(1, Math.max(0, (event.clientX - box.left) / box.width)) : 0;
    setActive(Math.round(ratio * (points.length - 1)));
  }
  const at = (left: number, top?: number): { left: string; top?: string } => ({ left: `${left}%`, ...(top === undefined ? {} : { top: `${top}%` }) });
  return <div className="progress-metric progress-metric--pronunciation">
    <div className="progress-metric__head">
      <span>{label}</span>
      <strong>{Math.round(latest.value)}</strong>
      <small>{latest.date === localDay() ? t("today") : t("on {date}", { date: shortDate(latest.date) })}
        {change !== null ? <> · <em className={change >= 0 ? "up" : "down"}>{t(change >= 0 ? "+{n} on the week before" : "{n} on the week before", { n: change })}</em></> : null}</small>
    </div>
    <div className="progress-plot" aria-hidden="true" onPointerMove={track} onPointerLeave={() => setActive(null)}>
      {[100, 50, 0].map(value => <span key={value} className="progress-gridline" style={{ top: `${100 - value}%` }}><em>{value}</em></span>)}
      <svg viewBox="0 0 100 100" preserveAspectRatio="none">
        <polyline points={points.map((item, index) => `${x(index)},${100 - item.value}`).join(" ")} fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      </svg>
      {active === null ? null : <i className="progress-crosshair" style={at(x(shown))} />}
      <i className="progress-dot" style={at(x(shown), 100 - current.value)} />
      {active === null ? null : <div className={`progress-tip${x(shown) > 60 ? " progress-tip--left" : ""}`} style={at(x(shown))}>
        <strong>{shortDate(current.date)}</strong>
        <span>{label} <b>{Math.round(current.value)}</b></span>
      </div>}
    </div>
    <div className="progress-axis" aria-hidden="true"><span>{shortDate(points[0].date)}</span>{points.length > 1 ? <span>{shortDate(points[points.length - 1].date)}</span> : null}</div>
  </div>;
}
