import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../../app/AuthProvider";
import { AuthActionFailure } from "../../lib/auth/authGateway";

type Phase = "checking" | "ready" | "submitting" | "success" | "invalid";

// Handles the Supabase recovery session established when the user clicks
// the reset link in their email. The recovery session makes the user
// authenticated; the new password is set via updateUser on the same session.
// After the password update, the user is signed out to require re-auth.
export function ResetPasswordScreen() {
  const { status, gateway, signOut } = useAuth();
  const navigate = useNavigate();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  // Give auth-js a window to process URL recovery tokens before showing
  // "invalid link" — the status may transition from loading through
  // unauthenticated to authenticated as detectSessionInUrl completes.
  const [settled, setSettled] = useState(false);

  useEffect(() => {
    if (status === "loading") return;
    const timer = setTimeout(() => setSettled(true), 2000);
    return () => clearTimeout(timer);
  }, [status]);

  const effectivePhase: Phase = success
    ? "success"
    : status === "authenticated"
      ? "ready"
      : settled && status === "unauthenticated"
        ? "invalid"
        : "checking";

  function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (password !== confirm) {
      setError("Passwords do not match.");
      return;
    }
    if (password.length < 6) {
      setError("Password must be at least 6 characters.");
      return;
    }
    setBusy(true);
    gateway
      .updatePassword(password)
      .then(() => signOut())
      .then(() => {
        setSuccess(true);
        navigate("/signin", {
          replace: true,
          state: { notice: "Password updated. Sign in with your new password." },
        });
      })
      .catch((err) => {
        if (err instanceof AuthActionFailure) {
          setError(err.message);
        } else {
          setError("Could not update the password. Please try again.");
        }
      })
      .finally(() => setBusy(false));
  }

  if (effectivePhase === "checking") {
    return (
      <div className="page-center" role="status">
        <p>Verifying recovery link…</p>
      </div>
    );
  }

  if (effectivePhase === "invalid") {
    return (
      <div className="page-center">
        <form className="card auth-card" onSubmit={(e) => e.preventDefault()}>
          <h1>Invalid link</h1>
          <p className="error" role="alert">
            This password-reset link is invalid or has expired. Please request a new one.
          </p>
          <Link to="/forgot-password" className="btn secondary">
            Request new link
          </Link>
          <Link to="/signin" className="btn link">
            Back to Sign in
          </Link>
        </form>
      </div>
    );
  }

  if (effectivePhase === "success") {
    return (
      <div className="page-center">
        <form className="card auth-card" onSubmit={(e) => e.preventDefault()}>
          <h1>Password updated</h1>
          <p className="notice" role="status">
            Password updated. Sign in with your new password.
          </p>
          <Link to="/signin" className="btn primary">
            Sign in
          </Link>
        </form>
      </div>
    );
  }

  // effectivePhase === "ready" or "submitting": show the new-password form
  return (
    <div className="page-center">
      <form className="card auth-card" onSubmit={submit}>
        <h1>Set new password</h1>
        <p className="muted">Choose a new password for your account.</p>
        <label htmlFor="new-password">New password</label>
        <input
          id="new-password"
          type="password"
          required
          minLength={6}
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <label htmlFor="confirm-password">Confirm new password</label>
        <input
          id="confirm-password"
          type="password"
          required
          autoComplete="new-password"
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          onBlur={() => {
            if (password && confirm && password !== confirm) {
              setError("Passwords do not match.");
            } else {
              setError(null);
            }
          }}
        />
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}
        <button className="btn primary" type="submit" disabled={busy || !password || !confirm}>
          {busy ? "Updating…" : "Update password"}
        </button>
      </form>
    </div>
  );
}
