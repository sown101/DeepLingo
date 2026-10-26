import { useState, type FormEvent } from "react";
import { Link, useNavigate, useLocation } from "react-router-dom";
import { useAuth } from "../../app/AuthProvider";
import { AuthActionFailure } from "../../lib/auth/authGateway";
import { safeInternalLocation } from "../../lib/navigation";
import { AuthLayout } from "./AuthLayout";

export function AuthScreen() {
  const { gateway } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(
    (location.state as { notice?: string } | null)?.notice ?? null,
  );

  // Return locations must remain internal application routes.
  const from = safeInternalLocation((location.state as { from?: unknown } | null)?.from) ?? "/onboarding";

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      if (mode === "signup") {
        const result = await gateway.signUp(email.trim(), password);
        if (result.needsConfirmation) {
          setNotice("Check your email to confirm your account, then sign in.");
          setMode("signin");
        } else {
          // New learners pass the server-checked onboarding gate first.
          navigate("/onboarding", { replace: true });
        }
      } else {
        await gateway.signIn(email.trim(), password);
        // /onboarding redirects complete profiles straight to /home.
        navigate(from ?? "/onboarding", { replace: true });
      }
    } catch (err) {
      if (err instanceof AuthActionFailure) {
        setError(err.message);
      } else {
        setError("Authentication failed. Please try again.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout>
      <form className="auth-card" onSubmit={submit}>
        <h1>{mode === "signin" ? "Welcome back" : "Create your account"}</h1>
        <p className="muted">
          {mode === "signin" ? "Sign in to continue learning." : "Create your learner account."}
        </p>
        <label htmlFor="email">Email</label>
        <input
          id="email"
          type="email"
          required
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <label htmlFor="password">Password</label>
        <input
          id="password"
          type="password"
          required
          minLength={8}
          autoComplete={mode === "signin" ? "current-password" : "new-password"}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}
        {notice ? (
          <p className="notice" role="status">
            {notice}
          </p>
        ) : null}
        <button className="btn primary" type="submit" disabled={busy}>
          {busy ? "Please wait…" : mode === "signin" ? "Sign in" : "Sign up"}
        </button>
        {mode === "signin" ? (
          <Link className="btn link" to="/forgot-password">
            Forgot password?
          </Link>
        ) : null}
        <button
          type="button"
          className="btn link"
          onClick={() => {
            setMode(mode === "signin" ? "signup" : "signin");
            setError(null);
            setNotice(null);
          }}
        >
          {mode === "signin" ? "Need an account? Sign up" : "Already have an account? Sign in"}
        </button>
        <Link className="btn link" to="/privacy">
          Privacy
        </Link>
      </form>
    </AuthLayout>
  );
}
