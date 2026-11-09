import { Link, useLocation } from "react-router-dom";
import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import type { Language, LearnerLanguageProfile } from "../../lib/api/dto";
import { AgentPrivacyCard } from "./AgentPrivacyCard";
import { TranscriptsCard } from "./TranscriptsCard";
import { AppearanceCard } from "./AppearanceCard";
import { DeleteAccountCard } from "./DeleteAccountCard";
import { YourDataCard } from "../privacy/YourDataCard";
import { DECLARED_LEVELS } from "../words/wordsModels";
import { T, useT } from "../../i18n/i18n";
import { Mascot } from "../../design/Mascot";
import { Icon } from "../../design/Icon";

// Learner account page: who is signed in, learning languages, own data and
// privacy links and the learner's own language choices.
export function AccountScreen() {
  const t = useT();
  const location = useLocation();
  const { onboarding } = useContainer();
  const profileQuery = useQuery({
    queryKey: ["language-profile"],
    queryFn: () => onboarding.loadProfile(),
  });
  const profile = profileQuery.data;
  useEffect(() => {
    if (location.hash === "#learning-preferences" && profile) {
      requestAnimationFrame(() => document.getElementById("learning-preferences")?.scrollIntoView({ block: "start" }));
    }
  }, [location.hash, profile]);
  const languagesQuery = useQuery({ queryKey: ["languages"], queryFn: () => onboarding.loadLanguages(), retry: false });
  // The account line names the languages instead of showing their codes.
  const languageName = (code: string | null) => (code ? languagesQuery.data?.find(language => language.code === code)?.name_en ?? code : "—");

  return (
    <section className="stack account-screen">
      <div className="page-head page-head--back">
        <Link className="dl-icon-btn" to="/home" aria-label={t("Home")} title={t("Home")}><Icon name="back" /></Link>
        <h1><T>Profile</T></h1>
      </div>

      {profileQuery.isPending || languagesQuery.isPending ? <p role="status"><T>Loading profile settings…</T></p> : null}
      {profileQuery.isError || languagesQuery.isError ? <div role="alert"><p><T>Your profile settings could not be loaded.</T></p>
        <button type="button" className="dl-btn dl-btn--secondary" onClick={() => { void profileQuery.refetch(); void languagesQuery.refetch(); }}><T>Retry profile settings</T></button>
      </div> : null}
      {profile && languagesQuery.data ? <LanguageSettings profile={profile} languages={languagesQuery.data.filter(language => language.is_active)} /> : null}

      <div className="account-card">
        <Mascot className="account-avatar-art" />
        <div className="stack tight">
          <strong><T>Your account</T></strong>
          {profile ? (
            <span className="muted small">
              <T learning={languageName(profile.learning_language)} support={languageName(profile.support_language)}>{"Learning {learning} · explained in {support}"}</T>
            </span>
          ) : null}
        </div>
      </div>

      <AppearanceCard />

      <AgentPrivacyCard />

      <TranscriptsCard />

      <nav className="account-group" aria-label={t("Privacy and data")}>
        <p className="account-group-title"><T>Privacy and data</T></p>
        <Link className="account-row" to="/privacy">
          <span className="account-row-icon privacy" aria-hidden="true" />
          <span><T>Privacy notice</T></span>
        </Link>
      </nav>

      <YourDataCard />

      <DeleteAccountCard />
    </section>
  );
}

function LanguageSettings({ profile, languages }: { profile: LearnerLanguageProfile; languages: Language[] }) {
  const t = useT();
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
  return <form id="learning-preferences" className="card stack" onSubmit={submit}>
    <h2><T>Learning preferences</T></h2>
    <div className="stack tight"><label htmlFor="profile-learning-language"><T>Learning language</T></label>
      <select id="profile-learning-language" value={learning} disabled={save.isPending} onChange={event => {
        const language = event.target.value;
        setLearning(language); setLevel(language === profile.learning_language ? profile.declared_level ?? "" : ""); setLevelEdited(false);
      }}>
        {languages.map(language => <option key={language.code} value={language.code}>{language.name_en}</option>)}
      </select>
    </div>
    <div className="stack tight"><label htmlFor="profile-support-language"><T>Support language</T></label>
      <select id="profile-support-language" value={support} disabled={save.isPending} onChange={event => setSupport(event.target.value)}>
        {languages.map(language => <option key={language.code} value={language.code}>{language.name_en}</option>)}
      </select>
    </div>
    <div className="stack tight"><label htmlFor="profile-declared-level"><T>My level</T></label>
      <select id="profile-declared-level" value={level} disabled={save.isPending} onChange={event => { setLevel(event.target.value); setLevelEdited(true); }}>
        <option value="">{t("Not set")}</option>
        {levels.map(value => <option key={value} value={value}>{value}</option>)}
      </select>
    </div>
    <p className="small muted"><T>Your own estimate, not a test score. Used for word-level warnings and video coverage estimates.</T></p>
    {learning === support ? <p className="error small" role="alert"><T>Choose different learning and support languages.</T></p> : null}
    <button type="submit" className="dl-btn dl-btn--primary" disabled={!valid || save.isPending}>{save.isPending ? <T>Saving…</T> : <T>Save profile</T>}</button>
    {save.isError ? <p className="error" role="alert"><T>Your profile could not be saved. Please try again.</T></p> : null}
    {save.isSuccess ? <p role="status"><T>Profile saved.</T></p> : null}
  </form>;
}
