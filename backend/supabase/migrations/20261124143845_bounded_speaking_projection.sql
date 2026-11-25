-- Projection retries are independent of a Celery delivery and preserve already-committed evidence.
alter table v3.speaking_sessions
  add column projection_attempts smallint not null default 0,
  add column projection_token uuid,
  add column projection_lease_until timestamptz;

create function v3.claim_speaking_projection(p_session_id uuid)
returns uuid language plpgsql security invoker set search_path = '' as $$
declare
  lease uuid;
begin
  update v3.speaking_sessions
    set status = 'failed', error_code = 'analysis_failed', projection_token = null, projection_lease_until = null
    where id = p_session_id and status = 'projecting' and projection_attempts >= 3
      and projection_lease_until <= clock_timestamp();
  update v3.speaking_sessions
    set projection_attempts = projection_attempts + 1, projection_token = gen_random_uuid(),
      projection_lease_until = clock_timestamp() + interval '75 seconds'
    where id = p_session_id and status = 'projecting' and projection_attempts < 3
      and (projection_lease_until is null or projection_lease_until <= clock_timestamp())
    returning projection_token into lease;
  return lease;
end $$;

create function v3.finish_speaking_projection(p_session_id uuid, p_token uuid, p_success boolean)
returns text language sql security invoker set search_path = '' as $$
  update v3.speaking_sessions
    set status = case when p_success then 'completed' when projection_attempts >= 3 then 'failed' else 'projecting' end,
      error_code = case when not p_success and projection_attempts >= 3 then 'analysis_failed' else null end,
      projection_token = null, projection_lease_until = null
    where id = p_session_id and status = 'projecting' and projection_token = p_token
      and projection_lease_until > clock_timestamp()
    returning status;
$$;

create or replace function v3.recoverable_speaking_sessions()
returns table(id uuid) language sql stable security invoker set search_path = '' as $$
  select s.id from v3.speaking_sessions s
  where (s.status = 'projecting' and coalesce(s.projection_lease_until, s.created_at) <= now())
     or (s.expires_at > now() and (
          (s.status = 'queued' and s.created_at <= now() - interval '60 seconds')
          or (s.status = 'processing' and coalesce(s.analysis_lease_until, s.created_at) <= now())))
  order by s.created_at, s.id limit 25
$$;

revoke all on function v3.claim_speaking_projection(uuid) from public, anon, authenticated;
revoke all on function v3.finish_speaking_projection(uuid,uuid,boolean) from public, anon, authenticated;
grant execute on function v3.claim_speaking_projection(uuid) to service_role;
grant execute on function v3.finish_speaking_projection(uuid,uuid,boolean) to service_role;
