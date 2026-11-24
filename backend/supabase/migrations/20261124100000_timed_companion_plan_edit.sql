-- A timed plan edit must either commit with its undo ID or roll back as a unit.
create function v3.commit_timed_companion_plan_edit(
  p_user_id uuid, p_plan_id uuid, p_item_id uuid, p_change text, p_previous text,
  p_draft jsonb, p_deadline timestamptz
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  item_id uuid := p_item_id;
  edit_id uuid;
begin
  if p_deadline is null or clock_timestamp() >= p_deadline then
    raise exception 'Plan edit deadline exceeded' using errcode = '57014';
  end if;
  if p_item_id is null then
    if p_change is distinct from 'added' or p_previous is distinct from 'open'
       or jsonb_typeof(p_draft) is distinct from 'object' then
      return null;
    end if;
    select id into item_id
      from v3.append_companion_proposals(p_user_id, p_plan_id, jsonb_build_array(p_draft)) as appended(id);
    if item_id is null then return null; end if;
  elsif not exists (select 1 from v3.companion_proposals p
                     where p.id = p_item_id and p.plan_id = p_plan_id and p.user_id = p_user_id) then
    return null;
  end if;
  edit_id := v3.apply_companion_plan_edit(p_user_id, item_id, p_change, p_previous);
  if clock_timestamp() >= p_deadline then
    raise exception 'Plan edit deadline exceeded' using errcode = '57014';
  end if;
  if edit_id is null then
    if p_item_id is null then
      raise exception 'New plan item could not be bound to an edit' using errcode = '23514';
    end if;
    return null;
  end if;
  return jsonb_build_object('item_id', item_id, 'edit_id', edit_id);
end $$;

revoke all on function v3.commit_timed_companion_plan_edit(uuid, uuid, uuid, text, text, jsonb, timestamptz)
  from public, anon, authenticated;
grant execute on function v3.commit_timed_companion_plan_edit(uuid, uuid, uuid, text, text, jsonb, timestamptz)
  to service_role;
