import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useContainer } from "../../app/container";
import { useAuth } from "../../app/AuthProvider";

// FR-6.1: delete the account and everything that belongs to it, after a typed confirmation. The server
// deletes only the signed-in learner's own account; shared content such as videos stays.
const CONFIRMATION = "DELETE";

export function DeleteAccountCard() {
  const { client } = useContainer();
  const { signOut } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  async function remove() {
    setBusy(true);
    setFailed(false);
    try {
      await client.post("/learner/me/account/delete", { confirm: CONFIRMATION });
    } catch {
      setFailed(true);
      setBusy(false);
      return;
    }
    await signOut().catch(() => undefined);
    navigate("/signin", { replace: true });
  }

  return (
    <div className="card stack">
      <h2>Delete my account</h2>
      {!open ? (
        <>
          <p className="muted small">
            Deletes your account and everything that belongs to it: your words, notebooks, progress and
            what the agent knows about you. This cannot be undone. Videos shared by everyone stay.
          </p>
          <button type="button" className="btn secondary" onClick={() => setOpen(true)}>Delete my account</button>
        </>
      ) : (
        <>
          <label className="stack tight">Type {CONFIRMATION} to confirm
            <input value={typed} autoComplete="off" disabled={busy} onChange={(event) => setTyped(event.target.value)} />
          </label>
          <div className="row">
            <button type="button" className="btn primary" disabled={typed !== CONFIRMATION || busy} onClick={() => void remove()}>
              Delete my account and data
            </button>
            <button type="button" className="btn ghost" disabled={busy} onClick={() => { setOpen(false); setTyped(""); setFailed(false); }}>Cancel</button>
          </div>
          {failed ? <p className="error" role="alert">Your account could not be deleted. Nothing was removed. Please try again.</p> : null}
        </>
      )}
    </div>
  );
}
