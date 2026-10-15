import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { YourDataCard } from "../privacy/YourDataCard";

// Learner account page: who is signed in, learning languages, own data and
// privacy links. Read-only except the existing learner-owned data actions.
export function AccountScreen() {
  const { onboarding } = useContainer();
  const profileQuery = useQuery({
    queryKey: ["language-profile"],
    queryFn: () => onboarding.loadProfile(),
  });
  const profile = profileQuery.data;

  return (
    <section className="stack account-screen">
      <div className="page-head">
        <h1>Profile</h1>
      </div>

      <div className="account-card">
        <span className="account-avatar" aria-hidden="true" />
        <div className="stack tight">
          <strong>Your account</strong>
          {profile ? (
            <span className="muted small">
              Learning {profile.learning_language ?? "—"} · explained in {profile.support_language ?? "—"}
            </span>
          ) : null}
        </div>
      </div>

      <nav className="account-group" aria-label="Privacy and data">
        <p className="account-group-title">Privacy and data</p>
        <Link className="account-row" to="/companion/memory">
          <span className="account-row-icon memory" aria-hidden="true" />
          <span>Companion memory</span>
        </Link>
        <Link className="account-row" to="/privacy">
          <span className="account-row-icon privacy" aria-hidden="true" />
          <span>Privacy notice</span>
        </Link>
      </nav>

      <YourDataCard />
    </section>
  );
}
