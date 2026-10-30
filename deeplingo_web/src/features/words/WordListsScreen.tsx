import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { listErrorCode } from "./listsModels";
import { T, useT, tr } from "../../i18n/i18n";
import { NotebookTopicSuggestions } from "./NotebookTopicSuggestions";

// L1b: the learner's named lists ("Travel", "IELTS Part 2"). A list only groups words; deleting
// one never removes a word from My words.
export function WordListsScreen() {
  const t = useT();
  const { lists, onboarding } = useContainer();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [showSuggestions, setShowSuggestions] = useState(false);
  const profileQuery = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile() });
  const language = profileQuery.data?.learning_language ?? null;
  const listsQuery = useQuery({
    queryKey: ["word-lists", language],
    queryFn: () => lists.list(language ?? undefined),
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
      <div className="row between">
        <h1><T>Notebooks</T></h1>
        <Link className="btn ghost small" to="/words"><T>Back to my words</T></Link>
      </div>
      <p className="muted">
        <T>Group words by topic or exam, then paste many at once. A word can belong to more than one notebook. The app finds each word in the dictionary and asks you only when a word has more than one meaning.</T>
      </p>

      <button className="btn secondary" disabled={!language} onClick={() => setShowSuggestions(value => !value)}>
        {showSuggestions ? t("Close suggestions") : t("Agent suggests word groups")}
      </button>
      {showSuggestions && language ? <NotebookTopicSuggestions key={language} language={language} /> : null}
      <form className="card row" onSubmit={submit}>
        <label htmlFor="new-list-name" className="sr-only"><T>Notebook name</T></label>
        <input id="new-list-name" type="text" placeholder={t("New notebook, e.g. “Travel”")} value={name} maxLength={60}
               onChange={(event) => setName(event.target.value)} />
        <button type="submit" className="btn secondary" disabled={!name.trim() || !language || create.isPending}>
          {create.isPending ? <T>Creating…</T> : <T>Create notebook</T>}
        </button>
      </form>
      {create.isError ? <p className="error" role="alert">{createError(create.error)}</p> : null}

      {listsQuery.isLoading || profileQuery.isLoading ? <p role="status"><T>Loading your notebooks…</T></p> : null}
      {listsQuery.isError || profileQuery.isError ? (
        <div role="alert">
          <p className="error"><T>Your notebooks could not be loaded.</T></p>
          <button type="button" className="btn secondary" onClick={() => void listsQuery.refetch()}><T>Retry</T></button>
        </div>
      ) : null}
      {listsQuery.isSuccess && listsQuery.data.length === 0 ? (
        <p className="muted"><T>No notebooks yet. Create one above to start adding words.</T></p>
      ) : null}
      <ul className="word-list">
        {(listsQuery.data ?? []).map((list) => (
          <li key={list.id} className="card word-row">
            <Link to={`/words/lists/${encodeURIComponent(list.id)}`}>
              <span className="expression">{list.name}</span>
            </Link>
            <p className="small muted">
              <T n={list.wordCount}>{list.wordCount === 1 ? "{n} word" : "{n} words"}</T>
              {list.waitingCount > 0 ? ` · ${list.waitingCount} waiting for you` : ""}
            </p>
          </li>
        ))}
      </ul>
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
