import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import type { LearnerSkillState } from "../../lib/api/dto";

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
        <button type="button" className="btn ghost" onClick={() => skillsQuery.refetch()}>
          Refresh
        </button>
      </div>

      {skillsQuery.isLoading ? <p role="status">Loading your progress…</p> : null}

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
