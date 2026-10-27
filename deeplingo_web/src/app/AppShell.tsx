import { Suspense, useEffect, useLayoutEffect, useRef } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { NavLink } from "react-router-dom";
import { useAuth } from "./AuthProvider";
import { RouteContentLoading } from "./RouteSuspense";

const NAV_ITEMS = [
  { to: "/home", label: "Home", icon: "M3.5 10.2 12 3.5l8.5 6.7V19a1.5 1.5 0 0 1-1.5 1.5h-4.5v-6h-5v6H5A1.5 1.5 0 0 1 3.5 19z" },
  { to: "/library", label: "Library", icon: "M4.5 5h15A1.5 1.5 0 0 1 21 6.5v11a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5v-11A1.5 1.5 0 0 1 4.5 5zM10 9.5v5l4.5-2.5z" },
  { to: "/words", label: "Words", icon: "M5 4.5h11A2.5 2.5 0 0 1 18.5 7v12.5H7.5A2.5 2.5 0 0 1 5 17zM5 17a2.5 2.5 0 0 1 2.5-2.5h11M9 8.5h6" },
  { to: "/speaking", label: "Speaking", icon: "M12 3a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3zM5 11a7 7 0 0 0 14 0M12 18v3" },
  { to: "/learning-progress", label: "Progress", icon: "M4 20h16M6 16v-5M12 16V7M18 16V3" },
  // The former mastery-based /progress route remains retired.
  // M1 D1: no Review entry; Quick review (Home) is the review, an open old Review session resumes at /review.
] as const;

export function AppShell() {
  const { signOut } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const navRef = useRef<HTMLElement>(null);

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
          <nav className="topnav" aria-label="Primary" ref={navRef}>
            <span className="topnav-pill" aria-hidden="true" />
            {NAV_ITEMS.map((item) => (
              <NavLink key={item.to} to={item.to} className={({ isActive }) => (isActive ? "active" : "")}>
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d={item.icon} />
                </svg>
                {item.label}
              </NavLink>
            ))}
          </nav>
        </div>
        <NavLink to="/account" className="account-chip" aria-label="Profile">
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
          Sign out
        </button>
      </header>
      <main className="content">
        {/* Lazy screens suspend here, so the shell and nav stay mounted. */}
        <Suspense fallback={<RouteContentLoading />}>
          <Outlet />
        </Suspense>
      </main>
    </div>
  );
}
