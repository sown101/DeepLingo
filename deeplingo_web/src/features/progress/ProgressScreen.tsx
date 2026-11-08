import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { T, useT } from "../../i18n/i18n";
import { ActivityHeatmap, HEATMAP_DAYS } from "../home/HomeEvidence";
import "../home/home.css";
import "./progress.css";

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
  const points = days.map((day, index) => `${days.length === 1 ? 50 : index / (days.length - 1) * 100},${100 - day.pronunciation}`).join(" ");

  return <section className="home-screen progress-screen">
    <h1><T>Progress</T></h1>
    <section className="dl-card home-evidence-card" aria-label={t("Activity")}>
      <h2><T>Activity</T></h2>
      {calendar.data ? <ActivityHeatmap calendar={calendar.data} /> : calendar.isError ? <p role="alert"><T>Your activity could not be loaded.</T></p> : null}
    </section>
    <section className="dl-card home-evidence-card" aria-label={t("Words")}>
      <h2><T>Words</T></h2>
      {saved.isError ? <p role="alert"><T>Your words could not be loaded.</T></p> : <ul className="progress-stages">
        {STAGES.map(stage => {
          const count = mine.filter(word => stage.test(word.rung)).length;
          return <li key={stage.label}><span>{t(stage.label)}</span>
            <span className="dl-progress" aria-hidden="true"><i style={{ width: `${mine.length ? count / mine.length * 100 : 0}%` }} /></span><strong>{count}</strong></li>;
        })}
      </ul>}
    </section>
    <section className="dl-card home-evidence-card" aria-label={t("Pronunciation")}>
      <h2><T>Pronunciation</T></h2>
      {speech.isError ? <p role="alert"><T>Your pronunciation results could not be loaded.</T></p>
        : speech.data && days.length === 0 ? <p><T>Speak with Tata to see your pronunciation here.</T></p>
        : days.length ? <>
          <svg className="progress-line" viewBox="0 0 100 100" preserveAspectRatio="none" role="img"
            aria-label={t("Latest pronunciation score: {n}", { n: days[days.length - 1].pronunciation })}>
            <polyline points={points} fill="none" stroke="currentColor" strokeWidth="2" vectorEffect="non-scaling-stroke" />
          </svg>
          {speech.data!.weak_words.length ? <div className="home-word-chips">{speech.data!.weak_words.map(word => <span key={word} className="dl-chip dl-chip--todo" lang={language}>{word}</span>)}</div> : null}
        </> : null}
    </section>
  </section>;
}
