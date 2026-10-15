import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import type { LearnerSkillState } from "../../lib/api/dto";
import { ActivityHeatmap } from "./ActivityHeatmap";
import type { MasteryState, MasterySummary } from "./progressApi";

// Display names for the stored mastery states (no thresholds are applied here).
const STATE_LABELS: Record<MasteryState, string> = {
  mastered: "Mastered",
  understood: "Understood",
  familiar: "Familiar",
  introduced: "Introduced",
  weak: "Needs practice",
  unknown: "Not yet assessed",
};
const STATE_ORDER: MasteryState[] = ["mastered", "understood", "familiar", "introduced", "weak", "unknown"];

const SKILL_LABELS: Record<string, string> = {
  listening: "Listening",
  reading: "Reading",
  vocabulary: "Vocabulary",
  grammar: "Grammar",
  speaking: "Speaking",
  pronunciation: "Pronunciation",
};

export function ProgressScreen() {
  const { progress } = useContainer();

  const skillsQuery = useQuery({
    queryKey: ["progress", "skills"],
    queryFn: () => progress.loadSkills(),
    retry: false,
  });

  const calendarQuery = useQuery({
    queryKey: ["progress", "activity-calendar"],
    queryFn: () => progress.loadActivityCalendar(84),
    retry: false,
  });
  const masteryQuery = useQuery({
    queryKey: ["progress", "mastery-summary"],
    queryFn: () => progress.loadMasterySummary(5),
    retry: false,
  });

  const skills = skillsQuery.data ?? [];
  // Only skills with real server evidence (sample_count > 0) are shown.
  // Onboarding-created zero-evidence rows (e.g. speaking/pronunciation) are
  // not presented as assessments.
  const assessed = skills.filter((s) => s.sample_count > 0);
  const languages = [...new Set(assessed.map((s) => s.language_code))];

  return (
    <section className="stack">
      <div className="page-head">
        <h1>Progress</h1>
      </div>

      {skillsQuery.isLoading ? <p role="status">Loading your progress…</p> : null}

      {masteryQuery.data && masteryQuery.data.total_concepts > 0 ? (
        <MasteryCard summary={masteryQuery.data} />
      ) : null}

      {skillsQuery.isError ? (
        <div className="card error-card" role="alert">
          <p>Your progress could not be loaded.</p>
          <button type="button" className="btn secondary" onClick={() => skillsQuery.refetch()}>
            Retry
          </button>
        </div>
      ) : null}

      {!skillsQuery.isLoading && !skillsQuery.isError && assessed.length === 0 ? (
        <div className="card empty-state">
          <h2>No assessed skills yet</h2>
          <p className="muted">
            Practice a video first — your skills update after server assessment.
          </p>
          <Link className="btn primary" to="/library">
            Open Library
          </Link>
        </div>
      ) : null}

      {languages.map((language) => (
        <div key={language} className="card">
          <h2 className="capitalize">{language}</h2>
          <ul className="skill-list">
            {assessed
              .filter((s) => s.language_code === language)
              .map((skill) => (
                <SkillRow key={`${skill.language_code}-${skill.skill}`} skill={skill} />
              ))}
          </ul>
          <p className="small muted">
            Scores are practice estimates from your learning evidence. They are not certifications.
          </p>
        </div>
      ))}

      <div className="progress-row">
        <section className="card progress-calendar" aria-labelledby="progress-days">
          <div className="home-section-head">
            <h2 id="progress-days">Practice days</h2>
            {calendarQuery.data ? (
              <span className="muted small">
                {calendarQuery.data.current_streak_days}-day streak · last 12 weeks
              </span>
            ) : null}
          </div>
          {calendarQuery.data ? (
            <ActivityHeatmap days={calendarQuery.data.days} label="Practice in the last 12 weeks" />
          ) : calendarQuery.isError ? (
            <p className="muted small">Your practice calendar is unavailable right now.</p>
          ) : (
            <p className="muted small" role="status">Loading your practice days…</p>
          )}
        </section>

        {masteryQuery.data && masteryQuery.data.strongest.length > 0 ? (
          <section className="card progress-strongest" aria-labelledby="progress-strongest">
            <h2 id="progress-strongest">Strongest words</h2>
            <ol className="strong-list">
              {masteryQuery.data.strongest.map((word) => {
                const pct = Math.round(word.overall * 100);
                return (
                  <li key={word.concept_id}>
                    <span className="strong-word" lang={word.language_code}>{word.text}</span>
                    <span className="skill-bar" aria-hidden="true">
                      <span className="skill-bar-fill strong" style={{ width: `${pct}%` }} />
                    </span>
                    <span className="home-skill-pct">{pct}%</span>
                  </li>
                );
              })}
            </ol>
          </section>
        ) : null}
      </div>
    </section>
  );
}

function SkillRow({ skill }: { skill: LearnerSkillState }) {
  const percent = Math.round(skill.score * 100);
  // Circumference of r=42 is ~264; the ring shows the server score only.
  const offset = 264 * (1 - Math.min(100, Math.max(0, percent)) / 100);
  return (
    <li className="skill-row skill-tile">
      <span className="skill-ring" role="img" aria-label={`${percent} percent`}>
        <svg viewBox="0 0 100 100" aria-hidden="true">
          <circle cx="50" cy="50" r="42" className="skill-ring-track" />
          <circle
            cx="50"
            cy="50"
            r="42"
            className="skill-ring-fill"
            style={{ ["--ring-offset" as string]: `${offset}` }}
          />
        </svg>
        <span className="skill-score">{percent}%</span>
      </span>
      <span className="skill-name">{SKILL_LABELS[skill.skill] ?? skill.skill}</span>
      <span className="skill-samples small muted">
        {skill.sample_count} sample{skill.sample_count === 1 ? "" : "s"}
      </span>
    </li>
  );
}

function MasteryCard({ summary }: { summary: MasterySummary }) {
  const counts = new Map(summary.by_state.map((item) => [item.state, item.count]));
  const present = STATE_ORDER.filter((state) => (counts.get(state) ?? 0) > 0);
  return (
    <section className="mastery-card" aria-labelledby="progress-words">
      <div className="mastery-head">
        <h2 id="progress-words">Words you’re learning</h2>
        <span className="mastery-total">{summary.total_concepts}</span>
      </div>
      <div className="mastery-bar" role="img" aria-label={present.map((s) => `${STATE_LABELS[s]} ${counts.get(s)}`).join(", ")}>
        {present.map((state) => (
          <span
            key={state}
            className={`mastery-seg ${state}`}
            style={{ flexGrow: counts.get(state) ?? 0 }}
          />
        ))}
      </div>
      <ul className="mastery-legend">
        {present.map((state) => (
          <li key={state}>
            <i className={`mastery-dot ${state}`} aria-hidden="true" />
            {STATE_LABELS[state]} {counts.get(state)}
          </li>
        ))}
      </ul>
    </section>
  );
}
