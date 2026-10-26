import { Link, useNavigate, useSearchParams } from "react-router-dom";
import type { CompanionEntry } from "./companionModels";
import { CompanionConversation } from "./CompanionConversation";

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
        <h1>Talk with your companion</h1>
        <p className="error" role="alert">This conversation link is not valid.</p>
        <Link to="/home" className="btn secondary">Back home</Link>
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
        onLeave={() => navigate(selected.item ? `/library/videos/${selected.item}` : "/home")}
      />
    </div>
  );
}
