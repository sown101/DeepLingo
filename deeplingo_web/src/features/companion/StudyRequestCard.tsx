import { Link } from "react-router-dom";
import { T } from "../../i18n/i18n";

/** Practice the agent put in the learner's notebook; the learner can open it there (and dismiss it). */
export function StudyRequestCard({ request }: { request: { kind: "grammar_redo" | "word_review"; item: string; title: string | null } }) {
  return (
    <div className="card stack" role="status">
      <strong><T>Added to your notebook</T></strong>
      <p className="small">{request.title ?? request.item}</p>
      <Link className="dl-btn dl-btn--plain dl-btn--sm" to={request.kind === "grammar_redo" ? "/words/lists?tab=grammar" : "/words/lists"}><T>Open notebook</T></Link>
    </div>
  );
}
