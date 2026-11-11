import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { useContainer } from "../../app/container";
import { T, useT } from "../../i18n/i18n";
import { levelOfRung, type NotebookWord } from "./notebook/model";
import { NotebookPage } from "./NotebookPage";
import { RUNG_LABELS, type MyWord } from "./wordsModels";

function toNotebookWord(word: MyWord): NotebookWord {
  return {
    conceptId: word.conceptId, languageCode: word.languageCode, text: word.text, traditional: word.traditional, reading: word.reading,
    gloss: word.gloss, note: word.note, favorite: word.favorite, status: word.status === "backlog" ? "active" : word.status, rung: word.rung,
    levelLabel: word.levelLabel, aboveLevel: word.aboveLevel, saved: word.saved, nextReviewAt: word.nextReviewAt,
  };
}

// Every saved word of the language being learned, or one level of the shelf chart with ?level=0..4.
// Intentional saves are immediately available for review. Known words come only from the
// server's known check; pausing a saved word keeps it out of review.
export function MyWordsScreen() {
  const t = useT();
  const { words, onboarding, learningSession } = useContainer();
  const queryClient = useQueryClient();
  const [params] = useSearchParams();
  const rawLevel = params.get("level");
  const level = rawLevel !== null && /^[0-4]$/.test(rawLevel) ? Number(rawLevel) : null;
  const profileQuery = useQuery({ queryKey: ["language-profile"], queryFn: () => onboarding.loadProfile() });
  const language = profileQuery.data?.learning_language ?? null;
  const wordsQuery = useQuery({
    queryKey: ["my-words", language],
    queryFn: () => words.list(language ?? undefined),
    enabled: profileQuery.isSuccess,
  });
  // M1 S7d: words taken out of Quick review can be brought back here.
  const skipsQuery = useQuery({ queryKey: ["quick-review-skips"], queryFn: () => learningSession.listQuickReviewSkips() });
  const restore = useMutation({
    mutationFn: (conceptId: string) => learningSession.restoreQuickReviewWord(conceptId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["quick-review-skips"] }),
  });

  if (wordsQuery.isLoading || profileQuery.isLoading) return <p role="status"><T>Loading your words…</T></p>;
  if (wordsQuery.isError || profileQuery.isError || !wordsQuery.data) {
    return <div role="alert">
      <p className="error"><T>Your words could not be loaded.</T></p>
      <button type="button" className="dl-btn dl-btn--secondary" onClick={() => void (profileQuery.isError ? profileQuery.refetch() : wordsQuery.refetch())}><T>Retry</T></button>
    </div>;
  }

  const all = wordsQuery.data.words.map(toNotebookWord);
  const shown = level === null ? all : all.filter(word => levelOfRung(word.rung) === level);
  const title = level === null ? t("All words") : t("Level: {name}", { name: t(RUNG_LABELS[level]) });
  const outOfReview = (skipsQuery.data?.words ?? []).filter(word => !all.some(mine => mine.conceptId === word.conceptId));
  return <NotebookPage scope={level === null ? "all" : `level-${level}`} listId={null} title={title} languageCode={language ?? ""} words={shown}>
    {level === null ? <OutOfQuickReview words={outOfReview} busy={restore.isPending} onRestore={conceptId => restore.mutate(conceptId)} /> : null}
    {restore.isError ? <p className="error" role="alert"><T>That word could not be added back. Please try again.</T></p> : null}
  </NotebookPage>;
}

// M1 S7d: words removed from Quick review that are not in this list (looked up, never saved).
function OutOfQuickReview({ words, busy, onRestore }: {
  words: { conceptId: string; text: string }[]; busy: boolean; onRestore: (conceptId: string) => void;
}) {
  const t = useT();
  if (words.length === 0) return null;
  return <section className="nbp-card nbp-out" aria-labelledby="out-of-quick-review">
    <h2 id="out-of-quick-review"><T>Out of Quick review</T></h2>
    <ul>
      {words.map(word => <li key={word.conceptId}>
        <span>{word.text}</span>
        <button type="button" className="nb-chip-btn" disabled={busy} aria-label={t("Add {word} back to Quick review", { word: word.text })} onClick={() => onRestore(word.conceptId)}>
          <T>Add back</T>
        </button>
      </li>)}
    </ul>
  </section>;
}
