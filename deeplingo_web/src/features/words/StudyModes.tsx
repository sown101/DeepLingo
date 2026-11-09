import { Link } from "react-router-dom";
import { T, useT } from "../../i18n/i18n";
import { Icon } from "../../design/Icon";
import "./words.css";

// The study modes of a word set. Flashcards only flip (the schedule does not change); Learn asks
// stored questions that the server grades and that move the review schedule. The modes stay open
// on an empty set: Quick review also holds words the learner only looked up, and its own screen
// says when there is nothing to study.
export function StudyModes({ groupId }: { groupId?: string }) {
  const t = useT();
  const group = groupId ? `&group_id=${encodeURIComponent(groupId)}` : "";
  return <nav className="study-modes dl-stagger" aria-label={t("Study modes")}>
    <StudyMode to={`/review/quick?mode=review${group}`} icon="questions" title="Learn" primary />
    <StudyMode to={`/review/quick?mode=familiarize${group}`} icon="review" title="Flashcards" />
    <StudyMode to={`/review/quick?mode=review&question_type=cloze${group}`} icon="dictation" title="Fill in the blank" />
    {groupId ? <StudyMode to={`/agent?mode=voice&practice=roleplay&entry=home&topic=${encodeURIComponent(groupId)}`} icon="mic"
      title="Practise with Tata" /> : null}
  </nav>;
}

function StudyMode({ to, icon, title, primary = false }: { to: string; icon: "questions" | "review" | "dictation" | "mic"; title: string; primary?: boolean }) {
  return <Link className={`dl-card dl-card--tap study-mode${primary ? " study-mode--primary" : ""}`} to={to}>
    <span className="study-mode__icon" aria-hidden="true"><Icon name={icon} /></span>
    <strong><T>{title}</T></strong>
  </Link>;
}
