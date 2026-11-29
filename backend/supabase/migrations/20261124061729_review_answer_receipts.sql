-- This receipt belongs to its activity row and shares its account-delete lifecycle.
alter table v3.learner_activity_log
  add column review_receipt jsonb,
  add constraint learner_activity_log_review_receipt_check check (
    review_receipt is null or (
      source_type is not distinct from 'review_deck'
      and jsonb_typeof(review_receipt) is not distinct from 'object'
      and coalesce(review_receipt->>'fingerprint' ~ '^[0-9a-f]{64}$', false)
      and jsonb_typeof(review_receipt->'expected') is not distinct from 'string'
    )
  );

create function v3.submit_review_answer_with_receipt(
    p_user_id uuid, p_concept_id uuid, p_transition jsonb, p_log jsonb, p_receipt jsonb
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  event_id text := p_log->>'client_event_id';
  prior v3.learner_activity_log%rowtype;
  result jsonb;
begin
  if event_id is null or p_receipt is null
     or not coalesce(p_receipt->>'fingerprint' ~ '^[0-9a-f]{64}$', false)
     or jsonb_typeof(p_receipt->'expected') is distinct from 'string' then
    raise exception 'Invalid review receipt' using errcode = '22023';
  end if;
  -- Use the same transaction lock as submit_review_answer, including during a rolling upgrade.
  perform pg_advisory_xact_lock(hashtextextended(p_user_id::text || ':' || event_id, 0));
  select * into prior from v3.learner_activity_log
   where user_id = p_user_id and client_event_id = event_id;
  if found then
    if prior.item_type is distinct from 'concept' or prior.item_id is distinct from p_concept_id::text
       or prior.language_code is distinct from p_log->>'language_code'
       or prior.kind is distinct from p_log->>'kind' or prior.source_type is distinct from 'review_deck'
       or prior.source_id is distinct from nullif(p_log->>'source_id', '')
       or prior.review_receipt->>'fingerprint' is distinct from p_receipt->>'fingerprint' then
      return jsonb_build_object('status', 'event_conflict');
    end if;
    return jsonb_build_object('status', 'duplicate', 'outcome', prior.outcome,
                              'detail', prior.detail, 'review_receipt', prior.review_receipt);
  end if;

  result := v3.submit_review_answer(p_user_id, p_concept_id, p_transition, p_log);
  if result->>'status' in ('applied', 'graded') then
    update v3.learner_activity_log
       set review_receipt = jsonb_build_object('fingerprint', p_receipt->>'fingerprint',
                                               'expected', p_receipt->>'expected')
     where user_id = p_user_id and client_event_id = event_id;
  end if;
  return result;
end $$;

revoke all on function v3.submit_review_answer_with_receipt(uuid, uuid, jsonb, jsonb, jsonb)
  from public, anon, authenticated;
grant execute on function v3.submit_review_answer_with_receipt(uuid, uuid, jsonb, jsonb, jsonb)
  to service_role;
