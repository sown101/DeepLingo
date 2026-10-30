import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContainer } from "../../app/container";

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

export function NotebookTopicSuggestions({ language }: { language: string }) {
  const { words, client } = useContainer();
  const queries = useQueryClient();
  const ownWords = useQuery({ queryKey: ["my-words", language], queryFn: () => words.list(language), retry: false });
  const choices = (ownWords.data?.words ?? []).filter(word => word.saved && word.languageCode === language);
  const [selected, setSelected] = useState(new Set<string>());
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [confirmed, setConfirmed] = useState<Record<string, string>>({});
  const propose = useMutation({ retry: false, mutationFn: async () => groupsFrom(await client.post<unknown>(
    "/learner/me/lists/topic-proposals", { concept_ids: [...selected] }), selected),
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
  return <section className="card stack" aria-label="Agent đề xuất gom từ">
    <h2>Agent đề xuất gom từ</h2>
    <p>Chọn tối đa 50 từ đã lưu. Agent chỉ đề xuất; xác nhận từng nhóm để tạo hoặc thêm vào sổ tay cùng tên.</p>
    {ownWords.isPending ? <p role="status">Đang tải từ đã lưu…</p> : null}
    {ownWords.isError ? <p role="alert">Không tải được từ. <button onClick={() => void ownWords.refetch()}>Thử lại</button></p> : null}
    {!groups ? <div className="stack">
      <fieldset disabled={propose.isPending}><legend>Chọn từ đã lưu ({selected.size}/50)</legend>
        {choices.map(word => <label key={word.conceptId} className="row"><input type="checkbox"
          checked={selected.has(word.conceptId)} disabled={!selected.has(word.conceptId) && selected.size >= 50}
          onChange={() => setSelected(old => { const next = new Set(old); if (next.has(word.conceptId)) next.delete(word.conceptId); else next.add(word.conceptId); return next; })} />
          {word.text}{word.gloss ? ` — ${word.gloss}` : ""}</label>)}
      </fieldset>
      {ownWords.isSuccess && !choices.length ? <p>Bạn chưa có từ đã lưu cho ngôn ngữ này.</p> : null}
      <button className="btn secondary" disabled={!selected.size || propose.isPending} onClick={() => propose.mutate()}>Đề xuất nhóm</button>
      {propose.isError ? <p role="alert">Chưa có đề xuất hợp lệ. Bạn có thể thử lại.</p> : null}
    </div> : <div className="stack">
      {groups.map(group => <article className="card stack" key={group.name}>
        <h3>{group.name}</h3><ul>{group.concept_ids.map(id => <li key={id}>{choices.find(word => word.conceptId === id)?.text}</li>)}</ul>
        {confirmed[group.name] ? <Link to={`/words/lists/${confirmed[group.name]}`}>Mở sổ tay {group.name}</Link> :
          <button className="btn primary" disabled={apply.isPending} onClick={() => apply.mutate(group)}>Xác nhận nhóm {group.name}</button>}
      </article>)}
      {apply.isError ? <p role="alert">Chưa xác nhận được kết quả. Bấm xác nhận lại cùng nhóm để thử lại.</p> : null}
      <button disabled={apply.isPending} onClick={() => { setGroups(null); apply.reset(); }}>Bỏ đề xuất / chọn lại</button>
    </div>}
  </section>;
}
