import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../../app/AuthProvider";
import { AuthActionFailure } from "../../lib/auth/authGateway";
import { AuthLayout } from "./AuthLayout";

// Requests a Supabase Auth password-reset email. The UI never reveals
// whether an account exists (neutral confirmation copy).
export function ForgotPasswordScreen() {
  const { gateway } = useAuth();
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const redirectTo = window.location.origin + "/reset-password";
      await gateway.resetPassword(email.trim(), redirectTo);
      setSubmitted(true);
    } catch (err) {
      if (err instanceof AuthActionFailure) {
        setError(err.message);
      } else {
        setError("Could not send the reset email. Please try again.");
      }
    } finally {
      setBusy(false);
    }
  }

  if (submitted) {
    return (
      <AuthLayout>
        <form className="auth-card" onSubmit={(e) => e.preventDefault()}>
          <h1>Check your email</h1>
          <p className="notice" role="status">
            If an account exists for this email, a reset link has been sent.
          </p>
          <button type="button" className="btn link" onClick={() => setSubmitted(false)}>
            Use a different email
          </button>
          <Link className="btn secondary" to="/signin">
            Back to Sign in
          </Link>
        </form>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout>
      <form className="auth-card" onSubmit={submit}>
        <h1>Reset password</h1>
        <p className="muted">Enter your email to receive a password-reset link.</p>
        <label htmlFor="reset-email">Email</label>
        <input
          id="reset-email"
          type="email"
          required
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}
        <button className="btn primary" type="submit" disabled={busy}>
          {busy ? "Sending…" : "Send reset link"}
        </button>
        <Link className="btn link" to="/signin">
          Back to Sign in
        </Link>
      </form>
    </AuthLayout>
  );
}
