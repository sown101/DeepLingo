-- Bind each undo to the edit that produced the action card.
alter table v3.companion_proposals
  add column agent_edit_id uuid,
  add column agent_edit_kind text,
  add constraint companion_proposals_agent_edit_chk check (
    (agent_edit_id is null and agent_edit_kind is null)
    or (agent_edit_id is not null and agent_edit_kind is not null and agent_edit_kind in ('added', 'removed'))
  );

create function v3.apply_companion_plan_edit(p_user_id uuid, p_item_id uuid, p_change text, p_previous text)
returns uuid language sql volatile security invoker set search_path = '' as $$
  update v3.companion_proposals
  set status = case when p_change = 'added' then 'open' else 'dismissed' end,
      decided_at = case when p_change = 'removed' then now() else null end,
      agent_edit_id = gen_random_uuid(), agent_edit_kind = p_change
  where id = p_item_id and user_id = p_user_id and status = p_previous
    and ((p_change = 'added' and (status = 'dismissed' or (status = 'open' and agent_edit_id is null)))
         or (p_change = 'removed' and status = 'open'))
  returning agent_edit_id
$$;

create function v3.undo_companion_plan_edit(p_user_id uuid, p_item_id uuid, p_edit_id uuid, p_change text)
returns boolean language plpgsql security invoker set search_path = '' as $$
begin
  update v3.companion_proposals
  set status = case when p_change = 'removed' then 'open' else 'dismissed' end,
      decided_at = case when p_change = 'added' then coalesce(decided_at, now()) else null end
  where id = p_item_id and user_id = p_user_id and agent_edit_id = p_edit_id and agent_edit_kind = p_change
    and status in ('open', 'dismissed') and p_change in ('added', 'removed');
  return found;
end
$$;

revoke all on function v3.apply_companion_plan_edit(uuid, uuid, text, text) from public, anon, authenticated;
revoke all on function v3.undo_companion_plan_edit(uuid, uuid, uuid, text) from public, anon, authenticated;
grant execute on function v3.apply_companion_plan_edit(uuid, uuid, text, text) to service_role;
grant execute on function v3.undo_companion_plan_edit(uuid, uuid, uuid, text) to service_role;
