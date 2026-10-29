import { Link } from "react-router-dom";
import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import type { Language, LearnerLanguageProfile } from "../../lib/api/dto";
import { AgentPrivacyCard } from "./AgentPrivacyCard";
import { YourDataCard } from "../privacy/YourDataCard";
import { DECLARED_LEVELS } from "../words/wordsModels";

// Learner account page: who is signed in, learning languages, own data and
// privacy links and the learner's own language choices.
export function AccountScreen() {
  const { onboarding } = useContainer();
  const profileQuery = useQuery({
    queryKey: ["language-profile"],
    queryFn: () => onboarding.loadProfile(),
  });
  const profile = profileQuery.data;
  const languagesQuery = useQuery({ queryKey: ["languages"], queryFn: () => onboarding.loadLanguages(), retry: false });

  return (
    <section className="stack account-screen">
      <div className="page-head">
        <h1>Profile</h1>
      </div>

      {profileQuery.isPending || languagesQuery.isPending ? <p role="status">Loading profile settings…</p> : null}
      {profileQuery.isError || languagesQuery.isError ? <div role="alert"><p>Your profile settings could not be loaded.</p>
        <button type="button" className="btn secondary" onClick={() => { void profileQuery.refetch(); void languagesQuery.refetch(); }}>Retry profile settings</button>
      </div> : null}
      {profile && languagesQuery.data ? <LanguageSettings profile={profile} languages={languagesQuery.data.filter(language => language.is_active)} /> : null}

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

      <AgentPrivacyCard />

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

function LanguageSettings({ profile, languages }: { profile: LearnerLanguageProfile; languages: Language[] }) {
  const { onboarding } = useContainer();
  const queryClient = useQueryClient();
  const [learning, setLearning] = useState(profile.learning_language ?? "");
  const [support, setSupport] = useState(profile.support_language ?? "");
  const [level, setLevel] = useState(profile.declared_level ?? "");
  const [levelEdited, setLevelEdited] = useState(false);
  const levels = DECLARED_LEVELS[learning] ?? [];
  const valid = learning !== support && languages.some(language => language.code === learning)
    && languages.some(language => language.code === support);
  const save = useMutation({
    mutationFn: () => onboarding.saveProfile({ learningLanguageCode: learning, supportLanguageCode: support,
      ...(levelEdited || learning === profile.learning_language ? { declaredLevel: level } : {}) }),
    onSuccess: async updated => {
      queryClient.setQueryData(["language-profile"], updated);
      setLearning(updated.learning_language ?? ""); setSupport(updated.support_language ?? "");
      setLevel(updated.declared_level ?? ""); setLevelEdited(false);
      await queryClient.invalidateQueries();
    },
  });
  function submit(event: FormEvent) { event.preventDefault(); if (valid) save.mutate(); }
  return <form className="card stack" onSubmit={submit}>
    <h2>Learning preferences</h2>
    <div className="stack tight"><label htmlFor="profile-learning-language">Learning language</label>
      <select id="profile-learning-language" value={learning} disabled={save.isPending} onChange={event => {
        const language = event.target.value;
        setLearning(language); setLevel(language === profile.learning_language ? profile.declared_level ?? "" : ""); setLevelEdited(false);
      }}>
        {languages.map(language => <option key={language.code} value={language.code}>{language.name_en}</option>)}
      </select>
    </div>
    <div className="stack tight"><label htmlFor="profile-support-language">Support language</label>
      <select id="profile-support-language" value={support} disabled={save.isPending} onChange={event => setSupport(event.target.value)}>
        {languages.map(language => <option key={language.code} value={language.code}>{language.name_en}</option>)}
      </select>
    </div>
    <div className="stack tight"><label htmlFor="profile-declared-level">My level</label>
      <select id="profile-declared-level" value={level} disabled={save.isPending} onChange={event => { setLevel(event.target.value); setLevelEdited(true); }}>
        <option value="">Not set</option>
        {levels.map(value => <option key={value} value={value}>{value}</option>)}
      </select>
    </div>
    <p className="small muted">Your own estimate, not a test score. Used for word-level warnings and video coverage estimates.</p>
    {learning === support ? <p className="error small" role="alert">Choose different learning and support languages.</p> : null}
    <button type="submit" className="btn primary" disabled={!valid || save.isPending}>{save.isPending ? "Saving…" : "Save profile"}</button>
    {save.isError ? <p className="error" role="alert">Your profile could not be saved. Please try again.</p> : null}
    {save.isSuccess ? <p role="status">Profile saved.</p> : null}
  </form>;
}
