import type { ActivityDay } from "./progressApi";
import { useT } from "../../i18n/i18n";

// Shade buckets are presentation only; counts come from the server calendar.
function level(attempts: number): number {
  if (attempts <= 0) return 0;
  if (attempts <= 2) return 1;
  if (attempts <= 5) return 2;
  return 3;
}

/** Practice days as a week-column grid (oldest first, today last). */
export function ActivityHeatmap({ days, label }: { days: ActivityDay[]; label: string }) {
  const t = useT();
  const active = days.filter((day) => day.attempts > 0).length;
  return (
    <div
      className="heatmap"
      role="img"
      aria-label={t("{label}: practised on {active} of the last {days} days", { label, active, days: days.length })}
    >
      {days.map((day, index) => (
        <span
          key={day.date}
          className={`heatmap-cell l${level(day.attempts)}${index === days.length - 1 ? " today" : ""}`}
          title={t(day.attempts === 1 ? "{date}: {n} answer" : "{date}: {n} answers", { date: day.date, n: day.attempts })}
          style={{ animationDelay: `${Math.min(index, 90) * 6}ms` }}
        />
      ))}
    </div>
  );
}
