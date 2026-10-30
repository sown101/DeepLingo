import { Link, useLocation } from "react-router-dom";
import { CompanionConversation } from "./CompanionConversation";
import { T, useT } from "../../i18n/i18n";

export function AgentDock({ onClose }: { onClose: () => void }) {
  const t = useT();
  const location = useLocation();
  const item = location.pathname.match(/^\/library\/videos\/([0-9a-f-]{36})(?:\/|$)/i)?.[1] ?? null;
  const entry = item ? "video" : location.pathname.startsWith("/review") ? "review" : "home";
  const params = new URLSearchParams({ entry });
  if (item) params.set("item", item);
  return <aside id="agent-panel" className="agent-panel card stack" aria-label={t("Agent conversation")}>
    <div className="row between"><Link to={`/agent?${params}`}><T>Open full conversation</T></Link>
      <button type="button" className="btn ghost small" onClick={onClose} autoFocus><T>Close agent</T></button></div>
    <CompanionConversation entry={entry} item={item} embedded onLeave={onClose} />
  </aside>;
}
