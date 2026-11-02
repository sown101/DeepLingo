import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { T, useT } from "../../i18n/i18n";
import { localDay } from "../plan/planModels";

export function ProgressOverview({ independent, tracked }: { independent?: number; tracked?: number }) {
  const { progress } = useContainer();
  const t = useT();
  const calendar = useQuery({ queryKey: ["progress", "activity-calendar", 49], queryFn: () => progress.loadActivityCalendar(49), retry: false });
  const monday = new Date();
  monday.setHours(12, 0, 0, 0);
  monday.setDate(monday.getDate() - (monday.getDay() + 6) % 7);
  const weeks = Array.from({ length: 7 }, (_, index) => {
    const start = new Date(monday); start.setDate(start.getDate() - (6 - index) * 7);
    const end = new Date(start); end.setDate(end.getDate() + 7);
    return { start, attempts: calendar.data?.days.filter(day => day.date >= localDay(start) && day.date < localDay(end)).reduce((sum, day) => sum + day.attempts, 0) ?? 0 };
  });
  const peak = Math.max(1, ...weeks.map(week => week.attempts));
  return <div className="progress-overview">
    <section className="card stack">
      <div className="row between"><h2><T>Weekly practice</T></h2><span className="muted small"><T>Last 7 weeks</T></span></div>
      {calendar.isPending ? <p role="status"><T>Loading activity…</T></p> : calendar.isError ? <div><p className="muted"><T>Your activity could not be loaded.</T></p><button className="btn ghost small" onClick={() => void calendar.refetch()}><T>Retry activity</T></button></div> : <>
        <div className="progress-weeks" role="img" aria-label={weeks.map(week => `${week.start.toLocaleDateString(t("en-US"))}: ${week.attempts}`).join(", ")}>
          {weeks.map(({ start, attempts }, index) => <div className="progress-week" key={localDay(start)}><div className="progress-week-track"><span className={index === 6 ? "current" : ""} style={{ height: `${attempts ? Math.max(8, attempts / peak * 100) : 4}%` }} /></div><span>{start.toLocaleDateString(t("en-US"), { day: "numeric", month: "numeric" })}</span></div>)}
        </div>
        <p><T n={weeks[6].attempts}>{"{n} practice attempts this week."}</T></p>
        <span className="muted small"><T n={calendar.data.current_streak_days}>{"{n}-day streak"}</T></span>
      </>}
    </section>
    <section className="card stack progress-word-total"><h2><T>Words used independently</T></h2><strong>{independent === undefined ? "—" : independent.toLocaleString(t("en-US"))}</strong>{tracked !== undefined ? <span className="small muted"><T n={tracked}>{"{n} tracked words"}</T></span> : null}
      {independent !== undefined && tracked ? <span className="ratio-bar" aria-hidden="true"><i style={{ width: `${Math.min(100, independent / tracked * 100)}%` }} /></span> : null}</section>
  </div>;
}
