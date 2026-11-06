import { Link } from "react-router-dom";
import { T, useT } from "../../i18n/i18n";
import { Icon } from "../../design/Icon";
import "./words.css";

// Quizlet-style study modes at the top of a word set: the set is the place to study from, so
// Review is no longer a separate tab. Flashcards only flip (the schedule does not change); Learn
// asks stored questions that the server grades and that move the review schedule. The modes stay
// open on an empty set: Quick review also holds words the learner only looked up, and its own
// screen says when there is nothing to study.
export function StudyModes({ groupId }: { groupId?: string }) {
  const t = useT();
  const group = groupId ? `&group_id=${encodeURIComponent(groupId)}` : "";
  return <nav className="study-modes" aria-label={t("Study modes")}>
    <StudyMode to={`/review/quick?mode=familiarize${group}`} icon="book" title="Flashcards" hint="Flip through the words" />
    <StudyMode to={`/review/quick?mode=review${group}`} icon="review" title="Learn" hint="Answer questions; the review schedule updates" />
    {groupId ? <StudyMode to={`/agent?mode=voice&practice=roleplay&entry=home&topic=${encodeURIComponent(groupId)}`} icon="mic"
      title="Practise with Tata" hint="Use these words in a conversation" /> : null}
  </nav>;
}

function StudyMode({ to, icon, title, hint }: { to: string; icon: "book" | "review" | "mic"; title: string; hint: string }) {
  return <Link className="dl-card dl-card--compact dl-card--tap study-mode" to={to}>
    <span className="study-mode__icon" aria-hidden="true"><Icon name={icon} /></span>
    <span className="study-mode__text"><strong><T>{title}</T></strong><span><T>{hint}</T></span></span>
  </Link>;
}
