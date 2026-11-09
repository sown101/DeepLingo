import { useState } from "react";
import { Link } from "react-router-dom";
import { useContainer } from "../../app/container";
import { T } from "../../i18n/i18n";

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
      <h2><T>Your data</T></h2>
      <p className="muted"><T>Download everything DeepLingo stores about you, or manage what the agent knows about you in Profile.</T></p>
      <div className="row">
        <button type="button" className="dl-btn dl-btn--secondary" disabled={state === "loading"} onClick={() => void download()}>
          {state === "loading" ? <T>Preparing…</T> : <T>Download my data</T>}
        </button>
        <Link className="dl-btn dl-btn--plain" to="/account"><T>Profile</T></Link>
        <Link className="dl-btn dl-btn--plain" to="/privacy"><T>Privacy</T></Link>
      </div>
      {state === "failed" ? <p className="error" role="alert"><T>The download failed. Please try again.</T></p> : null}
    </div>
  );
}
