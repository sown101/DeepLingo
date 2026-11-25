-- Close requests in the transaction that records the qualifying activity.
create function v3.record_activity_with_closure(p_entry jsonb, p_request_kind text)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare recorded v3.learner_activity_log%rowtype;
begin
  insert into v3.learner_activity_log(user_id, language_code, client_event_id, kind, item_type, item_id,
                                     source_type, source_id, outcome, score, detail, occurred_at)
  select e.user_id, e.language_code, e.client_event_id, e.kind, e.item_type, e.item_id, e.source_type,
         e.source_id, e.outcome, e.score, e.detail, coalesce(e.occurred_at, now())
    from jsonb_populate_record(null::v3.learner_activity_log, p_entry) as e
  on conflict (user_id, client_event_id) do nothing
  returning * into recorded;
  if not found then return false; end if;

  if recorded.outcome = 'correct' then
    update v3.learner_study_requests
       set status = 'done', closed_at = now()
     where user_id = recorded.user_id and language_code = recorded.language_code
       and item_type = recorded.item_type and item_id = recorded.item_id
       and kind = p_request_kind and status = 'open';
  end if;
  return true;
end
$$;

create function v3.create_deduped_study_request(p_user_id uuid, p_language_code text, p_kind text, p_item_type text,
                                               p_item_id text, p_reason text, p_created_by text,
                                               p_created_after timestamptz)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare requested v3.learner_study_requests%rowtype;
begin
  perform pg_advisory_xact_lock(hashtextextended(
    jsonb_build_array('study_request', p_user_id, p_language_code, p_kind, p_item_type, p_item_id)::text, 0));
  select * into requested
    from v3.learner_study_requests
   where user_id = p_user_id and language_code = p_language_code and kind = p_kind
     and item_type = p_item_type and item_id = p_item_id and status = 'open' and created_at >= p_created_after
   order by created_at desc, id desc limit 1 for update;
  if found then
    return jsonb_build_object('request', to_jsonb(requested), 'created', false);
  end if;
  insert into v3.learner_study_requests(user_id, language_code, kind, item_type, item_id, reason, created_by)
    values (p_user_id, p_language_code, p_kind, p_item_type, p_item_id, p_reason, p_created_by)
    returning * into requested;
  return jsonb_build_object('request', to_jsonb(requested), 'created', true);
end
$$;

revoke all on function v3.record_activity_with_closure(jsonb, text) from public, anon, authenticated;
revoke all on function v3.create_deduped_study_request(uuid, text, text, text, text, text, text, timestamptz)
  from public, anon, authenticated;
grant execute on function v3.record_activity_with_closure(jsonb, text) to service_role;
grant execute on function v3.create_deduped_study_request(uuid, text, text, text, text, text, text, timestamptz)
  to service_role;
