import { Link, useNavigate, useSearchParams } from "react-router-dom";
import type { CompanionEntry } from "./companionModels";
import { CompanionConversation } from "./CompanionConversation";
import { T } from "../../i18n/i18n";

export { companionErrorMessage } from "./CompanionConversation";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function entryFrom(params: URLSearchParams): { entry: CompanionEntry; item: string | null } | null {
  const entry = params.get("entry") ?? "home";
  if (entry === "video") {
    const item = params.get("item") ?? "";
    return UUID_RE.test(item) ? { entry, item } : null;
  }
  return entry === "home" || entry === "review" ? { entry, item: null } : null;
}

export function CompanionScreen() {
  const [params] = useSearchParams();
  const selected = entryFrom(params);
  const navigate = useNavigate();

  if (!selected) {
    return (
      <div className="page companion-screen">
        <h1><T>Talk with your companion</T></h1>
        <p className="error" role="alert"><T>This conversation link is not valid.</T></p>
        <Link to="/home" className="dl-btn dl-btn--secondary"><T>Back home</T></Link>
      </div>
    );
  }

  return (
    <div className="page companion-screen">
      {/* A new entry selection is a new conversation. */}
      <CompanionConversation
        key={params.toString()}
        entry={selected.entry}
        item={selected.item}
        topicId={params.get("topic") ?? undefined}
        segmentId={selected.entry === "video" ? params.get("segment") ?? undefined : undefined}
        scenarioId={params.get("scenario") ?? undefined}
        swapRoles={params.get("swap") === "1"}
        onLeave={() => navigate(selected.item ? `/library/videos/${selected.item}/watch` : "/home")}
      />
    </div>
  );
}
