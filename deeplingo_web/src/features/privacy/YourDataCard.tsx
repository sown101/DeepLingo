import { useState } from "react";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";

// Learner-owned data: download everything stored about you, manage what the agent knows about you,
// read the privacy notice.
export function YourDataCard() {
  const { client } = useContainer();
  const [state, setState] = useState<"idle" | "loading" | "failed">("idle");

  async function download() {
    setState("loading");
    try {
      const data = await client.get<unknown>("/learner/me/export", { timeoutMs: 60_000 });
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "deeplingo-my-data.json";
      link.click();
      URL.revokeObjectURL(url);
      setState("idle");
    } catch {
      setState("failed");
    }
  }

  return (
    <div className="card">
      <h2>Your data</h2>
      <p className="muted">Download everything DeepLingo stores about you, or manage what the agent knows about you in Profile.</p>
      <div className="row">
        <button type="button" className="btn secondary" disabled={state === "loading"} onClick={() => void download()}>
          {state === "loading" ? "Preparing…" : "Download my data"}
        </button>
        <Link className="btn ghost" to="/account">Profile</Link>
        <Link className="btn ghost" to="/privacy">Privacy</Link>
      </div>
      {state === "failed" ? <p className="error" role="alert">The download failed. Please try again.</p> : null}
    </div>
  );
}
