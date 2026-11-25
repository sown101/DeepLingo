-- A waiting row can be resolved only once, including its saved word and membership.
create function v3.resolve_word_group_import_row(
  p_user_id uuid, p_group_id uuid, p_row_id uuid, p_concept_id uuid, p_entry_id uuid, p_sense_id text,
  p_level_label text, p_priority integer
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare waiting v3.word_group_import_rows%rowtype;
        language text;
        saved v3.saved_concepts%rowtype;
begin
  select g.language_code into language from v3.word_groups g where g.id = p_group_id and g.user_id = p_user_id
    for key share;
  if not found then return null; end if;
  select * into waiting from v3.word_group_import_rows
    where id = p_row_id and group_id = p_group_id and user_id = p_user_id for update;
  if not found then return null; end if;
  if not exists (select 1 from jsonb_array_elements(waiting.candidates) as c(value)
                 where c.value->>'entry_id' = p_entry_id::text and c.value->>'sense_id' = p_sense_id)
     or not exists (select 1 from v3.concepts c where c.id = p_concept_id and c.language_code = language
        and c.metadata->>'dictionary_entry_id' = p_entry_id::text and c.metadata->>'dictionary_sense_id' = p_sense_id) then
    raise exception 'sense_not_offered' using errcode = '22023';
  end if;

  insert into v3.saved_concepts as target(user_id, concept_id, save_source, status, explicit, priority,
                                            language_code, level_label, activated_at)
    values (p_user_id, p_concept_id, 'import', 'active', true, p_priority, language, p_level_label, now())
    on conflict (user_id, concept_id) do update set
      priority = greatest(target.priority, excluded.priority), explicit = true, updated_at = now()
    returning * into saved;
  insert into v3.word_group_items(group_id, saved_concept_id) values (p_group_id, saved.id)
    on conflict (group_id, saved_concept_id) do nothing;
  delete from v3.word_group_import_rows where id = p_row_id and user_id = p_user_id;
  return to_jsonb(saved);
end
$$;

revoke all on function v3.resolve_word_group_import_row(uuid, uuid, uuid, uuid, uuid, text, text, integer)
  from public, anon, authenticated;
grant execute on function v3.resolve_word_group_import_row(uuid, uuid, uuid, uuid, uuid, text, text, integer)
  to service_role;
