import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { T, useT } from "../../i18n/i18n";
import { activityFacts, DueChart, dueByDay, HeatmapLegend, YearHeatmap } from "../progress/activityCharts";
import type { ActivityCalendar } from "../progress/progressApi";
import type { MyWord } from "../words/wordsModels";

/** Saved words whose review time has come, longest overdue first. */
export function dueWords(words: MyWord[], now: Date) {
  return words
    .filter(word => word.saved && word.status === "active" && word.nextReviewAt !== null && new Date(word.nextReviewAt) <= now)
    .sort((a, b) => a.nextReviewAt!.localeCompare(b.nextReviewAt!));
}

// One card: a year of practice on the left (it opens Progress), the words coming due this week on the right.
export function HomeEvidence({ calendar, calendarFailed, retryCalendar, languageCode }: {
  calendar?: ActivityCalendar; calendarFailed: boolean; retryCalendar: () => void; languageCode: string;
}) {
  const { words } = useContainer();
  const t = useT();
  const wordQuery = useQuery({
    queryKey: ["home", "words", languageCode], queryFn: () => words.list(languageCode), retry: false,
  });
  const facts = calendar ? activityFacts(calendar, 365) : null;

  return <section className="dl-card home-activity-card">
    <div className="home-activity" aria-label={t("Activity")} role="group">
      {calendarFailed ? <div className="home-secondary-state"><p><T>Your activity could not be loaded.</T></p><button type="button" className="dl-btn dl-btn--plain dl-btn--sm" onClick={retryCalendar}><T>Retry</T></button></div>
        : !calendar || !facts ? <div className="home-skeleton home-skeleton-chart" aria-label={t("Loading activity…")} />
        : <>
          <Link to="/progress" className="home-activity__map" aria-label={t("Open Progress")}><YearHeatmap calendar={calendar} /></Link>
          <div className="home-activity__foot">
            <p className="act-facts">
              <T>Current streak</T> <b className="hi">{t("{n} days", { n: facts.current })}</b> · <T>Longest</T> <b>{t("{n} days", { n: facts.longest })}</b> · <T>Practised on</T> <b>{facts.share}%</b> <T>of days</T> · <T>Average</T> <b>{facts.average}</b>{t("/day")}
            </p>
            <HeatmapLegend />
          </div>
        </>}
    </div>
    <span className="home-activity__divider" aria-hidden="true" />
    <div className="home-due" aria-label={t("Words to review")} role="group">
      <div className="home-due__head">
        <span><b><T>Words to review</T></b><small><T>Next 7 days</T></small></span>
        <Link className="dl-btn dl-btn--primary dl-btn--sm home-due-action" to="/review/quick"><T>Review now</T></Link>
      </div>
      {wordQuery.isPending ? <div className="home-skeleton home-skeleton-chart" aria-label={t("Loading words…")} />
        : wordQuery.isError ? <div className="home-secondary-state"><p><T>Your words could not be loaded.</T></p><button type="button" className="dl-btn dl-btn--plain dl-btn--sm" onClick={() => void wordQuery.refetch()}><T>Retry</T></button></div>
        : <DueChart days={dueByDay(wordQuery.data.words)} />}
    </div>
  </section>;
}
