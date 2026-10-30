import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { NavLink } from "react-router-dom";
import { useAuth } from "./AuthProvider";
import { RouteContentLoading } from "./RouteSuspense";
import { T, useT } from "../i18n/i18n";

const AgentDock = lazy(() => import("../features/companion/AgentDock").then(module => ({ default: module.AgentDock })));

const NAV_ITEMS = [
  { to: "/home", label: "Home", icon: "M3.5 10.2 12 3.5l8.5 6.7V19a1.5 1.5 0 0 1-1.5 1.5h-4.5v-6h-5v6H5A1.5 1.5 0 0 1 3.5 19z" },
  { to: "/library", label: "Library", icon: "M4.5 5h15A1.5 1.5 0 0 1 21 6.5v11a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5v-11A1.5 1.5 0 0 1 4.5 5zM10 9.5v5l4.5-2.5z" },
  { to: "/words", label: "Words", icon: "M5 4.5h11A2.5 2.5 0 0 1 18.5 7v12.5H7.5A2.5 2.5 0 0 1 5 17zM5 17a2.5 2.5 0 0 1 2.5-2.5h11M9 8.5h6" },
  { to: "/review/quick", label: "Review", icon: "M5 4h14v16H5zM9 8h6M9 12h6M9 16h3" },
  { to: "/learning-progress", label: "Progress", icon: "M4 20h16M6 16v-5M12 16V7M18 16V3" },
  // The former mastery-based /progress route remains retired.
] as const;

export function AppShell() {
  const t = useT();
  const { signOut } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const navRef = useRef<HTMLElement>(null);
  const launcherRef = useRef<HTMLButtonElement>(null);
  const [agentOpen, setAgentOpen] = useState(false);
  const onAgentPage = location.pathname === "/agent";

  function closeAgent() {
    setAgentOpen(false);
    launcherRef.current?.focus();
  }

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "l" && !onAgentPage) {
        event.preventDefault();
        if (!event.repeat) {
          if (agentOpen) launcherRef.current?.focus();
          setAgentOpen(!agentOpen);
        }
      } else if (event.key === "Escape" && agentOpen) {
        setAgentOpen(false);
        launcherRef.current?.focus();
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [onAgentPage, agentOpen]);

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [location.pathname]);

  // Slide the capsule highlight under the active link. Purely presentational:
  // NavLink still owns which item is active.
  useLayoutEffect(() => {
    const nav = navRef.current;
    if (!nav) return;
    const place = () => {
      const active = nav.querySelector<HTMLElement>("a.active");
      nav.style.setProperty("--pill-w", active ? `${active.offsetWidth}px` : "0px");
      nav.style.setProperty("--pill-x", active ? `${active.offsetLeft}px` : "0px");
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [location.pathname]);

  return (
    <div className="app-shell">
      <header className="topbar">
        <NavLink to="/home" className="brand">
          <span className="brand-mark" aria-hidden="true" />
          DeepLingo
        </NavLink>
        <div className="topnav-wrap">
          <nav className="topnav" aria-label={t("Primary")} ref={navRef}>
            <span className="topnav-pill" aria-hidden="true" />
            {NAV_ITEMS.map((item) => (
              <NavLink key={item.to} to={item.to} className={({ isActive }) => (isActive ? "active" : "")}>
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d={item.icon} />
                </svg>
                {t(item.label)}
              </NavLink>
            ))}
          </nav>
        </div>
        <NavLink to="/account" className="account-chip" aria-label={t("Profile")}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.5 20.5a7.5 7.5 0 0 1 15 0" />
          </svg>
        </NavLink>
        <button
          type="button"
          className="btn ghost"
          onClick={() => {
            // AuthProvider handles failure visibly while the learner scope stays closed.
            signOut().then(() => navigate("/signin", { replace: true })).catch(() => {});
          }}
        >
          <T>Sign out</T>
        </button>
      </header>
      <div className={agentOpen && !onAgentPage ? "agent-layout with-agent" : "agent-layout"}>
        <main className="content">
          {/* Lazy screens suspend here, so the shell and nav stay mounted. */}
          <Suspense fallback={<RouteContentLoading />}>
            <Outlet />
          </Suspense>
        </main>
        {agentOpen && !onAgentPage ? <Suspense fallback={<p role="status"><T>Opening agent…</T></p>}>
          <AgentDock key={location.pathname} onClose={closeAgent} />
        </Suspense> : null}
      </div>
      {!onAgentPage ? <button ref={launcherRef} type="button" className="btn primary agent-launcher" aria-label={t("Open agent")}
        aria-expanded={agentOpen} aria-controls="agent-panel" aria-keyshortcuts="Control+L Meta+L" onClick={() => setAgentOpen(open => !open)}>
        <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5H4l-2 2V11.5a9.5 9.5 0 0 1 19 0Z" /><path d="M7 10h10M7 14h6" />
        </svg>
      </button> : null}
    </div>
  );
}
