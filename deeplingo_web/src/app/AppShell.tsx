import { useEffect } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { NavLink } from "react-router-dom";
import { useAuth } from "./AuthProvider";

export function AppShell() {
  const { signOut } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [location.pathname]);

  return (
    <div className="app-shell">
      <header className="topbar">
        <NavLink to="/home" className="brand">
          DeepLingo
        </NavLink>
        <nav className="topnav" aria-label="Primary">
          <NavLink to="/home" className={({ isActive }) => (isActive ? "active" : "")}>
            Home
          </NavLink>
          <NavLink to="/library" className={({ isActive }) => (isActive ? "active" : "")}>
            Library
          </NavLink>
          <NavLink to="/speaking" className={({ isActive }) => (isActive ? "active" : "")}>
            Speaking
          </NavLink>
          <NavLink to="/progress" className={({ isActive }) => (isActive ? "active" : "")}>
            Progress
          </NavLink>
        </nav>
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
        <Outlet />
      </main>
    </div>
  );
}
