import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { useAuth } from "../../app/AuthProvider";
import type { Language } from "../../lib/api/dto";

export function OnboardingScreen() {
  const { onboarding } = useContainer();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { publicQueryClient } = useAuth();
  const profileQuery = useQuery({
    queryKey: ["language-profile"],
    queryFn: () => onboarding.loadProfile(),
    retry: false,
  });
  const languagesQuery = useQuery({
    queryKey: ["languages"],
    queryFn: () => onboarding.loadLanguages(),
    retry: false,
  }, publicQueryClient);

  const [learning, setLearning] = useState<string>("");
  const [support, setSupport] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (profileQuery.data?.is_complete) {
      navigate("/home", { replace: true });
    }
  }, [profileQuery.data, navigate]);

  const languages: Language[] = (languagesQuery.data ?? []).filter((l) => l.is_active);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const profile = await onboarding.saveProfile({
        learningLanguageCode: learning,
        supportLanguageCode: support,
      });
      queryClient.setQueryData(["language-profile"], profile);
      navigate("/home", { replace: true });
    } catch {
      setError("We could not save your language choice. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  if (profileQuery.isLoading || languagesQuery.isLoading) {
    return (
      <div className="page-center" role="status">
        <p>Loading your profile…</p>
      </div>
    );
  }
  if (profileQuery.isError || languagesQuery.isError) {
    return (
      <div className="page-center">
        <p>We could not load your learner profile.</p>
        <button className="btn primary" onClick={() => { profileQuery.refetch(); languagesQuery.refetch(); }}>
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="page-center">
      <form className="card auth-card" onSubmit={submit}>
        <h1>Choose your languages</h1>
        <p className="muted">What do you want to learn, and in which language?</p>
        <label htmlFor="learning">Learning language</label>
        <select id="learning" required value={learning} onChange={(e) => setLearning(e.target.value)}>
          <option value="" disabled>
            Select a language
          </option>
          {languages.map((l) => (
            <option key={l.code} value={l.code}>
              {l.name_en}
            </option>
          ))}
        </select>
        <label htmlFor="support">Support language</label>
        <select id="support" required value={support} onChange={(e) => setSupport(e.target.value)}>
          <option value="" disabled>
            Select a language
          </option>
          {languages.map((l) => (
            <option key={l.code} value={l.code}>
              {l.name_en}
            </option>
          ))}
        </select>
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}
        <button className="btn primary" type="submit" disabled={busy || learning === support}>
          {busy ? "Saving…" : "Start learning"}
        </button>
      </form>
    </div>
  );
}
