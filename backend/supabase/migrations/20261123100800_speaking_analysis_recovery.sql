-- A lease exceeds the worker's 60-second hard limit. Reconciliation can recover abandoned work.
alter table v3.speaking_sessions
  add column analysis_claim uuid,
  add column analysis_lease_until timestamptz;

create index speaking_sessions_pending_analysis_idx on v3.speaking_sessions(created_at)
  where status in ('queued', 'processing', 'projecting');

create function v3.claim_speaking_event_analysis(p_session_id uuid)
returns uuid language sql volatile security invoker set search_path = '' as $$
  update v3.speaking_sessions
    set status = 'processing', analysis_claim = gen_random_uuid(), analysis_lease_until = now() + interval '75 seconds'
  where id = p_session_id and expires_at > now()
    and (status = 'queued' or (status = 'processing' and coalesce(analysis_lease_until, created_at) <= now()))
  returning analysis_claim
$$;

create function v3.complete_claimed_speaking_session(p_session_id uuid, p_claim uuid, p_uses jsonb, p_model text)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare learner uuid;
begin
  select user_id into learner from v3.speaking_sessions
    where id = p_session_id and status = 'processing' and analysis_claim = p_claim
      and analysis_lease_until > now() for update;
  if not found then return '[]'::jsonb; end if;
  perform 1 from v3.learner_agent_consent where user_id = learner and voice_consent for share;
  if not found then
    update v3.speaking_sessions set status = 'failed', error_code = 'analysis_failed' where id = p_session_id;
    return '[]'::jsonb;
  end if;
  return v3.complete_speaking_session(p_session_id, p_uses, p_model);
end
$$;

create function v3.recoverable_speaking_sessions()
returns table(id uuid) language sql stable security invoker set search_path = '' as $$
  select s.id from v3.speaking_sessions s
  where (s.status = 'projecting')
     or (s.expires_at > now() and (
          (s.status = 'queued' and s.created_at <= now() - interval '60 seconds')
          or (s.status = 'processing' and coalesce(s.analysis_lease_until, s.created_at) <= now())))
  order by s.created_at, s.id limit 25
$$;

revoke all on function v3.claim_speaking_event_analysis(uuid) from public, anon, authenticated;
revoke all on function v3.complete_claimed_speaking_session(uuid, uuid, jsonb, text) from public, anon, authenticated;
revoke all on function v3.recoverable_speaking_sessions() from public, anon, authenticated;
grant execute on function v3.claim_speaking_event_analysis(uuid) to service_role;
grant execute on function v3.complete_claimed_speaking_session(uuid, uuid, jsonb, text) to service_role;
grant execute on function v3.recoverable_speaking_sessions() to service_role;
