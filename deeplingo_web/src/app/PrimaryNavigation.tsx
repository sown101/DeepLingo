import { NavLink, useLocation } from "react-router-dom";
import { Icon } from "../design/Icon";
import { useT } from "../i18n/i18n";

const ITEMS = [
  { to: "/home", label: "Home", icon: "home" },
  { to: "/library", label: "Library", icon: "library" },
  { to: "/words/lists", label: "Notebook", icon: "notebook" },
  { to: "/review/quick", label: "Review", icon: "review" },
  { to: "/learning-progress", label: "Progress", icon: "progress" },
] as const;

export function PrimaryNavigation() {
  const t = useT();
  const location = useLocation();
  return <div className="topnav-wrap"><nav className="topnav" aria-label={t("Primary")}>
    {ITEMS.map(item => <NavLink key={item.to} to={item.to} aria-label={t(item.label)} title={t(item.label)}
      className={({ isActive }) => isActive || (item.label === "Notebook" && location.pathname.startsWith("/words")) ? "active" : ""}>
      <Icon name={item.icon} /><span className="nav-label">{t(item.label)}</span>
    </NavLink>)}
  </nav></div>;
}
