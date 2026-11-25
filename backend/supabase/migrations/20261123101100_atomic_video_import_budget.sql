-- Charge the rolling new-video budget only when Library admission succeeds.
create function v3.admit_budgeted_video_import(
  p_user_id uuid, p_video_id uuid, p_limit integer, p_window_seconds integer
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare admitted jsonb; budget jsonb;
begin
  begin
    admitted := v3.admit_video_content_work(p_user_id, p_video_id, 'import');
    if admitted->'video'->>'learning_status' is distinct from 'ready' then
      budget := v3.charge_new_video_import(p_user_id, p_video_id, p_limit, p_window_seconds);
      if not coalesce((budget->>'allowed')::boolean, false) then
        raise exception 'new_video_budget_exhausted' using errcode = 'DL003';
      end if;
    end if;
    return admitted;
  exception when sqlstate 'DL003' then
    -- The inner transaction rolled back its membership and work-intent writes.
    return jsonb_build_object('budget', budget);
  end;
end
$$;

revoke all on function v3.admit_budgeted_video_import(uuid, uuid, integer, integer) from public, anon, authenticated;
grant execute on function v3.admit_budgeted_video_import(uuid, uuid, integer, integer) to service_role;
