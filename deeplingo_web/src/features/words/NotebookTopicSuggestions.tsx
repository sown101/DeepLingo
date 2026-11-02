import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";
import { useT } from "../../i18n/i18n";

type Group = { name: string; concept_ids: string[] };
function groupsFrom(value: unknown, selected: Set<string>): Group[] {
  if (!value || typeof value !== "object" || !("groups" in value) || !Array.isArray(value.groups)
    || !value.groups.length || value.groups.length > 5) throw new Error("Invalid topic proposal");
  const groups = value.groups as Group[];
  for (const group of groups) {
    if (!group || typeof group.name !== "string" || !group.name.trim() || group.name.length > 60
      || !Array.isArray(group.concept_ids) || !group.concept_ids.length || group.concept_ids.length > 50
      || new Set(group.concept_ids).size !== group.concept_ids.length
      || group.concept_ids.some(id => !selected.has(id))) throw new Error("Invalid topic selectors");
  }
  if (new Set(groups.map(g => g.name.toLocaleLowerCase())).size !== groups.length
    || new Set(groups.flatMap(g => g.concept_ids)).size !== selected.size) throw new Error("Incomplete topic proposal");
  return groups;
}

export function NotebookTopicSuggestions({ language, initialConceptId }: { language: string; initialConceptId?: string }) {
  const t = useT();
  const { words, client } = useContainer();
  const queries = useQueryClient();
  const ownWords = useQuery({ queryKey: ["my-words", language], queryFn: () => words.list(language), retry: false });
  const choices = (ownWords.data?.words ?? []).filter(word => word.saved && word.languageCode === language);
  const [selected, setSelected] = useState(new Set<string>(initialConceptId ? [initialConceptId] : []));
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [confirmed, setConfirmed] = useState<Record<string, string>>({});
  const selectedOwned = new Set([...selected].filter(id => choices.some(word => word.conceptId === id)));
  const propose = useMutation({ retry: false, mutationFn: async () => groupsFrom(await client.post<unknown>(
    "/learner/me/lists/topic-proposals", { concept_ids: [...selectedOwned] }), selectedOwned),
  onSuccess: value => { setGroups(value); setConfirmed({}); } });
  const apply = useMutation({ retry: false, mutationFn: async (group: Group) => {
    const raw = await client.post<unknown>("/learner/me/lists/apply-topic-proposal", { name: group.name, concept_ids: group.concept_ids });
    if (!raw || typeof raw !== "object" || !("group_id" in raw) || typeof raw.group_id !== "string"
      || !/^[0-9a-f-]{36}$/i.test(raw.group_id)) throw new Error("Invalid notebook result");
    return { name: group.name, id: raw.group_id };
  }, onSuccess: result => {
    setConfirmed(value => ({ ...value, [result.name]: result.id }));
    void queries.invalidateQueries({ queryKey: ["word-lists"] });
    void queries.invalidateQueries({ queryKey: ["word-list"] });
  } });
  return <section className="card stack" aria-label={t("Agent proposes word groups")}>
    {ownWords.isPending ? <p role="status">{t("Loading saved words…")}</p> : null}
    {ownWords.isError ? <p role="alert">{t("The words could not be loaded.")} <button onClick={() => void ownWords.refetch()}>{t("Retry")}</button></p> : null}
    {!groups ? <div className="stack">
      <fieldset disabled={propose.isPending}><legend>{t("Choose saved words ({n}/50)", { n: selected.size })}</legend>
        {choices.map(word => <label key={word.conceptId} className="row"><input type="checkbox"
          checked={selected.has(word.conceptId)} disabled={!selected.has(word.conceptId) && selected.size >= 50}
          onChange={() => setSelected(old => { const next = new Set(old); if (next.has(word.conceptId)) next.delete(word.conceptId); else next.add(word.conceptId); return next; })} />
          {word.text}{word.gloss ? ` — ${word.gloss}` : ""}</label>)}
      </fieldset>
      {ownWords.isSuccess && !choices.length ? <p>{t("You have no saved words for this language yet.")}</p> : null}
      <button className="btn secondary" disabled={!selectedOwned.size || propose.isPending} onClick={() => propose.mutate()}>{t("Propose groups")}</button>
      {propose.isError ? <p role="alert">{t("No valid proposal yet. You can try again.")}</p> : null}
    </div> : <div className="stack">
      {groups.map(group => <article className="card stack" key={group.name}>
        <h3>{group.name}</h3><ul>{group.concept_ids.map(id => <li key={id}>{choices.find(word => word.conceptId === id)?.text}</li>)}</ul>
        {confirmed[group.name] ? <Link to={`/words/lists/${confirmed[group.name]}`}>{t("Open notebook {name}", { name: group.name })}</Link> :
          <button className="btn primary" disabled={apply.isPending} onClick={() => apply.mutate(group)}>{t("Confirm group {name}", { name: group.name })}</button>}
      </article>)}
      {apply.isError ? <p role="alert">{t("The result could not be confirmed. Press confirm again for the same group to retry.")}</p> : null}
      <button disabled={apply.isPending} onClick={() => { setGroups(null); apply.reset(); }}>{t("Discard proposal / choose again")}</button>
    </div>}
  </section>;
}
