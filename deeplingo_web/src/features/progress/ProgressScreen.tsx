import { useState, type PointerEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { T, useT } from "../../i18n/i18n";
import { Icon } from "../../design/Icon";
import { ActivityHeatmap, HEATMAP_DAYS } from "../home/HomeEvidence";
import type { PronunciationDay } from "./progressApi";
import "../home/home.css";
import "./progress.css";

// Stages are ordered, so they share one hue from light to dark.
const STAGES = [
  { label: "New", test: (rung: number) => rung === 0 },
  { label: "Recognised", test: (rung: number) => rung === 1 || rung === 2 },
  { label: "Used with support", test: (rung: number) => rung === 3 },
  { label: "Used independently", test: (rung: number) => rung >= 4 },
];

export function ProgressScreen() {
  const t = useT();
  const { onboarding, progress, words } = useContainer();
  const profile = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile() });
  const language = profile.data?.learning_language ?? "";
  const calendar = useQuery({ queryKey: ["progress", "calendar"], queryFn: () => progress.loadActivityCalendar(HEATMAP_DAYS), retry: false });
  const saved = useQuery({ queryKey: ["progress", "words", language], queryFn: () => words.list(language), enabled: !!language, retry: false });
  const speech = useQuery({ queryKey: ["progress", "pronunciation", language], queryFn: () => progress.loadPronunciation(language), enabled: !!language, retry: false });
  const mine = saved.data?.words.filter(word => word.saved) ?? [];
  const days = speech.data?.days ?? [];
  const latest = days.length ? days[days.length - 1] : undefined;
  const stages = STAGES.map(stage => ({ label: stage.label, count: mine.filter(word => stage.test(word.rung)).length }));

  return <section className="home-screen progress-screen">
    <h1><T>Progress</T></h1>
    <div className="progress-stats dl-stagger">
      <Stat icon="flame" tone="accent" value={calendar.data?.current_streak_days} label={t("Streak")} />
      <Stat icon="calendar" value={calendar.data?.active_days} label={t("Active days")} />
      <Stat icon="check" tone="success" value={saved.data ? mine.filter(word => word.rung >= 3).length : undefined} label={t("Can use")} />
      <Stat icon="mic" value={latest ? Math.round(latest.pronunciation) : undefined} label={t("Pronunciation")} />
    </div>
    <div className="progress-grid dl-stagger">
      <section className="dl-card progress-card" aria-label={t("Activity")}>
        <h2><Icon name="calendar" /><T>Activity</T></h2>
        {calendar.data ? <ActivityHeatmap calendar={calendar.data} /> : calendar.isError ? <p role="alert"><T>Your activity could not be loaded.</T></p> : null}
      </section>
      <section className="dl-card progress-card" aria-label={t("Words")}>
        <h2><Icon name="book" /><T>Words</T></h2>
        {saved.isError ? <p role="alert"><T>Your words could not be loaded.</T></p> : <>
          <strong className="progress-total">{mine.length}</strong>
          <div className="progress-stack" aria-hidden="true">
            {stages.map((stage, index) => stage.count ? <i key={stage.label} className={`progress-stage-${index}`} style={{ flexGrow: stage.count }} title={`${t(stage.label)}: ${stage.count}`} /> : null)}
          </div>
          <ul className="progress-stages">
            {stages.map((stage, index) => <li key={stage.label}><i className={`progress-stage-${index}`} aria-hidden="true" /><span>{t(stage.label)}</span><strong>{stage.count}</strong></li>)}
          </ul>
        </>}
      </section>
      <section className="dl-card progress-card progress-card--wide" aria-label={t("Pronunciation")}>
        <h2><Icon name="mic" /><T>Pronunciation</T></h2>
        {speech.isError ? <p role="alert"><T>Your pronunciation results could not be loaded.</T></p>
          : speech.data && days.length === 0 ? <p><T>Speak with Tata to see your pronunciation here.</T></p>
          : days.length ? <>
            <PronunciationChart days={days} />
            {speech.data!.weak_words.length ? <div className="progress-weak">
              <h3><T>Words to practise</T></h3>
              <div className="home-word-chips">{speech.data!.weak_words.map(word => <span key={word} className="dl-chip dl-chip--todo" lang={language}>{word}</span>)}</div>
            </div> : null}
          </> : null}
      </section>
    </div>
  </section>;
}

function Stat({ icon, tone = "blue", value, label }: { icon: "flame" | "calendar" | "check" | "mic"; tone?: "blue" | "accent" | "success"; value?: number; label: string }) {
  return <div className="dl-card progress-stat">
    <span className={`progress-stat__icon progress-stat__icon--${tone}`} aria-hidden="true"><Icon name={icon} /></span>
    <div><strong>{value ?? "–"}</strong><span>{label}</span></div>
  </div>;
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
