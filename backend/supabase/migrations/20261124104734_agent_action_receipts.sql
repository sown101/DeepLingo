create table v3.agent_action_receipts (
  user_id uuid not null references v3.profiles(id) on delete cascade,
  operation_id uuid not null,
  action text not null check (action in ('plan_edit', 'study_request')),
  scope jsonb not null,
  result jsonb not null,
  expires_at timestamptz not null default (now() + interval '1 day'),
  primary key (user_id, operation_id)
);
create index agent_action_receipts_expiry_idx on v3.agent_action_receipts (expires_at);
alter table v3.agent_action_receipts enable row level security;
revoke all on v3.agent_action_receipts from public, anon, authenticated;
grant all on v3.agent_action_receipts to service_role;

create function v3.read_agent_action_receipt(p_user_id uuid, p_operation_id uuid, p_action text, p_scope jsonb)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare receipt v3.agent_action_receipts%rowtype;
begin
  select * into receipt from v3.agent_action_receipts
   where user_id = p_user_id and operation_id = p_operation_id and expires_at > clock_timestamp();
  if not found then return null; end if;
  if receipt.action is distinct from p_action or receipt.scope is distinct from p_scope then
    raise exception 'Agent action receipt conflicts with this operation' using errcode = '23514';
  end if;
  return receipt.result;
end $$;

create function v3.commit_received_plan_edit(
  p_user_id uuid, p_operation_id uuid, p_scope jsonb, p_plan_id uuid, p_item_id uuid,
  p_change text, p_previous text, p_draft jsonb, p_deadline timestamptz
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare result jsonb;
begin
  perform pg_advisory_xact_lock(hashtextextended(jsonb_build_array(p_user_id, p_operation_id)::text, 0));
  result := v3.read_agent_action_receipt(p_user_id, p_operation_id, 'plan_edit', p_scope);
  if result is not null then return result; end if;

  result := v3.commit_timed_companion_plan_edit(p_user_id, p_plan_id, p_item_id, p_change,
                                                 p_previous, p_draft, p_deadline);
  if result is not null then
    insert into v3.agent_action_receipts(user_id, operation_id, action, scope, result)
    values (p_user_id, p_operation_id, 'plan_edit', p_scope, result);
    if clock_timestamp() >= p_deadline then
      raise exception 'Plan edit deadline exceeded' using errcode = '57014';
    end if;
  end if;
  return result;
end $$;

create function v3.create_received_study_request(
  p_user_id uuid, p_operation_id uuid, p_language_code text, p_kind text,
  p_item_type text, p_item_id text, p_created_after timestamptz, p_deadline timestamptz
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  scope jsonb := jsonb_build_array(p_language_code, p_kind, p_item_type, p_item_id);
  result jsonb;
begin
  perform pg_advisory_xact_lock(hashtextextended(jsonb_build_array(p_user_id, p_operation_id)::text, 0));
  result := v3.read_agent_action_receipt(p_user_id, p_operation_id, 'study_request', scope);
  if result is not null then return result; end if;

  result := v3.create_timed_study_request(p_user_id, p_language_code, p_kind, p_item_type,
                                           p_item_id, null, 'agent', p_created_after, p_deadline);
  result := jsonb_set(result, '{request,reason}', 'null'::jsonb);
  insert into v3.agent_action_receipts(user_id, operation_id, action, scope, result)
  values (p_user_id, p_operation_id, 'study_request', scope, result);
  if clock_timestamp() >= p_deadline then
    raise exception 'Study request deadline exceeded' using errcode = '57014';
  end if;
  return result;
end $$;

revoke all on function v3.read_agent_action_receipt(uuid, uuid, text, jsonb),
  v3.commit_received_plan_edit(uuid, uuid, jsonb, uuid, uuid, text, text, jsonb, timestamptz),
  v3.create_received_study_request(uuid, uuid, text, text, text, text, timestamptz, timestamptz)
  from public, anon, authenticated;
grant execute on function v3.read_agent_action_receipt(uuid, uuid, text, jsonb),
  v3.commit_received_plan_edit(uuid, uuid, jsonb, uuid, uuid, text, text, jsonb, timestamptz),
  v3.create_received_study_request(uuid, uuid, text, text, text, text, timestamptz, timestamptz) to service_role;

create or replace function v3.purge_expired_learner_data(p_limit integer default 1000)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare transcripts integer; scores integer;
begin
  if p_limit is null or p_limit < 1 or p_limit > 10000 then
    raise exception 'Invalid purge limit' using errcode = '22023';
  end if;
  delete from v3.learner_speech_transcripts where id in (
    select id from v3.learner_speech_transcripts where occurred_at <= now() - interval '12 months' limit p_limit);
  get diagnostics transcripts = row_count;
  delete from v3.learner_pronunciation_scores where id in (
    select id from v3.learner_pronunciation_scores where occurred_at <= now() - interval '12 months' limit p_limit);
  get diagnostics scores = row_count;
  delete from v3.agent_action_receipts receipt where (receipt.user_id, receipt.operation_id) in (
    select user_id, operation_id from v3.agent_action_receipts
    where expires_at <= now() order by expires_at limit p_limit
  );
  return jsonb_build_object('speech_transcripts', transcripts, 'pronunciation_scores', scores);
end $$;
