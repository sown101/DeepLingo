import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { listErrorCode } from "./listsModels";
import { T, useT, tr } from "../../i18n/i18n";
import "./words.css";
import { Icon } from "../../design/Icon";
import { Mascot } from "../../design/Mascot";

// L1b: the learner's named lists ("Travel", "IELTS Part 2"). A list only groups words; deleting
// one never removes a word from My words.
export function WordListsScreen() {
  const t = useT();
  const { lists, onboarding } = useContainer();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [naming, setNaming] = useState(false);
  const profileQuery = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile() });
  const language = profileQuery.data?.learning_language ?? null;
  const listsQuery = useQuery({
    // Every language together, each notebook labelled (owner decision 2026-11-08).
    queryKey: ["word-lists", "all"],
    queryFn: () => lists.list(),
    enabled: profileQuery.isSuccess,
  });
  const create = useMutation({
    mutationFn: (listName: string) => lists.create(language ?? "", listName),
    onSuccess: (created) => {
      void queryClient.invalidateQueries({ queryKey: ["word-lists"] });
      navigate(`/words/lists/${encodeURIComponent(created.id)}`);
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    if (trimmed && language) create.mutate(trimmed);
  }

  return (
    <section className="stack word-lists">
      <h1><T>Notebooks</T></h1>
      {create.isError ? <p className="error" role="alert">{createError(create.error)}</p> : null}

      {listsQuery.isLoading || profileQuery.isLoading ? <p role="status"><T>Loading your notebooks…</T></p> : null}
      {listsQuery.isError || profileQuery.isError ? (
        <div role="alert">
          <p className="error"><T>Your notebooks could not be loaded.</T></p>
          <button type="button" className="btn secondary" onClick={() => void listsQuery.refetch()}><T>Retry</T></button>
        </div>
      ) : null}
      <ul className="word-list">
        {/* "All words" is a set like any notebook: open it to study every saved word. */}
        <li><Link className="notebook-all" to="/words">
          <span className="notebook-all__icon" aria-hidden="true"><Icon name="book" /></span>
          <strong><T>All words</T></strong>
        </Link></li>
        {/* Grammar is studied on its own, not from a set of words. */}
        <li><Link className="notebook-grammar" to="/review/quick?mode=grammar">
          <span className="notebook-all__icon" aria-hidden="true"><Icon name="questions" /></span>
          <strong><T>Grammar</T></strong>
        </Link></li>
        {(listsQuery.data ?? []).map((list) => (
          <li key={list.id} className="card word-row notebook-tile">
            <Link to={`/words/lists/${encodeURIComponent(list.id)}`}>
              <span className="expression">{list.name}</span>
              <span className="dl-chip dl-chip--neutral notebook-language">{list.languageCode.toUpperCase()}</span>
              <span className="notebook-count">{t("{n} words", { n: list.wordCount })}</span>
            </Link>
          </li>
        ))}
        <li>{naming ? <form className="notebook-new notebook-new--open" onSubmit={submit} onKeyDown={(event) => { if (event.key === "Escape") setNaming(false); }}>
          <label htmlFor="new-list-name" className="sr-only"><T>Notebook name</T></label>
          <input id="new-list-name" type="text" autoFocus placeholder={t("Notebook name")} value={name} maxLength={60}
                 onChange={(event) => setName(event.target.value)} />
          <button type="submit" className="dl-btn dl-btn--primary dl-btn--sm" disabled={!name.trim() || !language || create.isPending}>
            <T>Create notebook</T>
          </button>
        </form> : <button type="button" className="notebook-new" onClick={() => setNaming(true)}>
          <span className="notebook-all__icon" aria-hidden="true"><Icon name="plus" /></span>
          <strong><T>New notebook</T></strong>
        </button>}</li>
      </ul>
      {listsQuery.isSuccess && listsQuery.data.length === 0 ? (
        <div className="card empty-state"><Mascot state="listen" /><p className="muted"><T>No notebooks yet.</T></p></div>
      ) : null}
    </section>
  );
}

function createError(error: unknown): string {
  switch (listErrorCode(error)) {
    case "list_name_taken": return tr("You already have a notebook with that name.");
    case "too_many_lists": return tr("You have reached the limit of notebooks. Delete one first.");
    case "language_not_learned": return tr("Choose the language you are learning first.");
    default: return tr("The notebook could not be created. Please try again.");
  }
}
