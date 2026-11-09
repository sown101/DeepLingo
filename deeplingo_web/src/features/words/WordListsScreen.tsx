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
      <header className="shelf-head">
        <h1><T>Notebooks</T></h1>
        <button type="button" className="dl-btn dl-btn--primary dl-btn--sm notebook-add" aria-expanded={naming} onClick={() => setNaming(value => !value)}>
          <Icon name="plus" /><T>New notebook</T>
        </button>
      </header>
      {naming ? <form className="shelf-new" onSubmit={submit} onKeyDown={(event) => { if (event.key === "Escape") setNaming(false); }}>
        <label htmlFor="new-list-name" className="sr-only"><T>Notebook name</T></label>
        <input id="new-list-name" type="text" autoFocus placeholder={t("Notebook name")} value={name} maxLength={60}
               onChange={(event) => setName(event.target.value)} />
        <button type="submit" className="dl-btn dl-btn--primary" disabled={!name.trim() || !language || create.isPending}>
          <T>Create notebook</T>
        </button>
      </form> : null}
      {create.isError ? <p className="error" role="alert">{createError(create.error)}</p> : null}

      {listsQuery.isLoading || profileQuery.isLoading ? <p role="status"><T>Loading your notebooks…</T></p> : null}
      {listsQuery.isError || profileQuery.isError ? (
        <div role="alert">
          <p className="error"><T>Your notebooks could not be loaded.</T></p>
          <button type="button" className="dl-btn dl-btn--secondary" onClick={() => void listsQuery.refetch()}><T>Retry</T></button>
        </div>
      ) : null}
      <nav className="shelf-shortcuts dl-stagger" aria-label={t("Notebooks")}>
        {/* "All words" is a set like any notebook: open it to study every saved word. */}
        <Link className="shelf-shortcut shelf-shortcut--all" to="/words">
          <span className="shelf-shortcut__icon" aria-hidden="true"><Icon name="book" /></span>
          <strong><T>All words</T></strong>
        </Link>
        {/* Grammar is studied on its own, not from a set of words. */}
        <Link className="shelf-shortcut" to="/review/quick?mode=grammar">
          <span className="shelf-shortcut__icon" aria-hidden="true"><Icon name="questions" /></span>
          <strong><T>Grammar</T></strong>
        </Link>
      </nav>
      <ul className="word-list dl-stagger">
        {(listsQuery.data ?? []).map((list) => (
          <li key={list.id} className="card notebook-tile">
            <Link to={`/words/lists/${encodeURIComponent(list.id)}`}>
              <span className="expression">{list.name}</span>
              <span className="notebook-tile__foot">
                <span className="notebook-count">{t("{n} words", { n: list.wordCount })}</span>
                <span className="notebook-language">{list.languageCode.toUpperCase()}</span>
              </span>
            </Link>
          </li>
        ))}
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
