-- Keep advisory lock deduplication and reject requests that expire while waiting to write.
create function v3.create_timed_study_request(
  p_user_id uuid, p_language_code text, p_kind text, p_item_type text, p_item_id text,
  p_reason text, p_created_by text, p_created_after timestamptz, p_deadline timestamptz
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  result jsonb;
begin
  if p_deadline is null or clock_timestamp() >= p_deadline then
    raise exception 'Study request deadline exceeded' using errcode = '57014';
  end if;
  result := v3.create_deduped_study_request(p_user_id, p_language_code, p_kind, p_item_type,
                                            p_item_id, p_reason, p_created_by, p_created_after);
  if clock_timestamp() >= p_deadline then
    raise exception 'Study request deadline exceeded' using errcode = '57014';
  end if;
  return result;
end $$;

revoke all on function v3.create_timed_study_request(uuid, text, text, text, text, text, text, timestamptz, timestamptz)
  from public, anon, authenticated;
grant execute on function v3.create_timed_study_request(uuid, text, text, text, text, text, text, timestamptz, timestamptz)
  to service_role;
