-- Keep the usage ladder projection tied to its evidence snapshot, including legitimate demotions.
alter table v3.saved_concepts add column rung_revision bigint not null default 0;

create function v3.bump_changed_rung_revision() returns trigger
language plpgsql set search_path = '' as $$
begin
  if new.rung is distinct from old.rung then
    new.rung_revision := old.rung_revision + 1;
  end if;
  return new;
end $$;
create trigger saved_concept_rung_revision before update of rung on v3.saved_concepts
for each row execute function v3.bump_changed_rung_revision();

create function v3.bump_target_evidence_revision() returns trigger
language plpgsql set search_path = '' as $$
begin
  if tg_op = 'UPDATE' or tg_op = 'DELETE' then
    update v3.saved_concepts set rung_revision = rung_revision + 1
      where user_id = old.user_id and concept_id = old.concept_id;
  end if;
  if tg_op = 'INSERT'
     or (tg_op = 'UPDATE' and (old.user_id, old.concept_id) is distinct from (new.user_id, new.concept_id)) then
    update v3.saved_concepts set rung_revision = rung_revision + 1
      where user_id = new.user_id and concept_id = new.concept_id;
  end if;
  return null;
end $$;
create trigger target_evidence_rung_revision after insert or update or delete on v3.target_events
for each row execute function v3.bump_target_evidence_revision();

-- Hold the owning group row until the new position has been inserted.
create function v3.add_word_group_import_row(p_group_id uuid, p_user_id uuid, p_raw_text text,
  p_user_gloss text, p_resolution text, p_candidates jsonb)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  next_position integer;
  created jsonb;
begin
  perform 1 from v3.word_groups where id = p_group_id and user_id = p_user_id for update;
  if not found then
    return null;
  end if;
  select coalesce(max(position), 0) + 1 into next_position
    from v3.word_group_import_rows where group_id = p_group_id;
  insert into v3.word_group_import_rows as r(group_id, user_id, position, raw_text, user_gloss, resolution, candidates)
  values (p_group_id, p_user_id, next_position, p_raw_text, p_user_gloss, p_resolution, p_candidates)
  returning to_jsonb(r) into created;
  return created;
end $$;
revoke all on function v3.bump_changed_rung_revision() from public, anon, authenticated;
revoke all on function v3.bump_target_evidence_revision() from public, anon, authenticated;
revoke all on function v3.add_word_group_import_row(uuid, uuid, text, text, text, jsonb) from public, anon, authenticated;
grant execute on function v3.add_word_group_import_row(uuid, uuid, text, text, text, jsonb) to service_role;
