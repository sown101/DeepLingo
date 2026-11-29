begin;
do $$
declare
  learner uuid := gen_random_uuid();
  stranger uuid := gen_random_uuid();
  plan uuid;
  edit_operation uuid := gen_random_uuid();
  request_operation uuid := gen_random_uuid();
  edit_scope jsonb := '["fixture", "add", "my_words", null]';
  draft jsonb := '{"kind":"my_words","minutes":5,"reason":"Fixture"}';
  cutoff timestamptz := clock_timestamp() - interval '7 days';
  first_edit jsonb;
  first_request jsonb;
begin
  insert into auth.users(id) values (learner), (stranger);
  insert into v3.profiles(id) values (learner), (stranger) on conflict (id) do nothing;
  insert into v3.companion_plans(user_id, language_code, plan_day, intro, text_source)
    values (learner, 'en', current_date, 'Fixture', 'template') returning id into plan;
  first_edit := v3.commit_received_plan_edit(learner, edit_operation, edit_scope, plan, null,
    'added', 'open', draft, clock_timestamp() + interval '5 seconds');
  if first_edit is null
     or v3.read_agent_action_receipt(learner, edit_operation, 'plan_edit', edit_scope) is distinct from first_edit
     or v3.commit_received_plan_edit(learner, edit_operation, edit_scope, plan, null,
        'added', 'open', draft, clock_timestamp() - interval '1 second') is distinct from first_edit
     or (select count(*) from v3.companion_proposals where plan_id = plan) <> 1 then
    raise exception 'A received plan edit must replay the exact item and undo ID without another write';
  end if;
  if v3.read_agent_action_receipt(stranger, edit_operation, 'plan_edit', edit_scope) is not null then
    raise exception 'A receipt from a different learner is visible';
  end if;
  begin
    perform v3.read_agent_action_receipt(learner, edit_operation, 'plan_edit', '["another action"]');
    raise exception 'A receipt accepted a different operation scope';
  exception when check_violation then null;
  end;

  first_request := v3.create_received_study_request(learner, request_operation, 'en', 'grammar_redo',
    'grammar_point', 'fixture-grammar', cutoff, clock_timestamp() + interval '5 seconds');
  if first_request->>'created' is distinct from 'true'
     or v3.create_received_study_request(learner, request_operation, 'en', 'grammar_redo',
        'grammar_point', 'fixture-grammar', cutoff, clock_timestamp() - interval '1 second')
          is distinct from first_request
     or (select count(*) from v3.learner_study_requests where user_id = learner) <> 1 then
    raise exception 'A received study request must replay its creation outcome';
  end if;
  if has_function_privilege('authenticated', 'v3.read_agent_action_receipt(uuid,uuid,text,jsonb)', 'execute') then
    raise exception 'A frontend role can read receipts directly';
  end if;
  update v3.agent_action_receipts set expires_at = now() - interval '1 second'
   where user_id = learner and operation_id = request_operation;
  perform v3.purge_expired_learner_data(10);
  if exists (select 1 from v3.agent_action_receipts where user_id = learner and operation_id = request_operation)
     or not exists (select 1 from v3.agent_action_receipts where user_id = learner and operation_id = edit_operation)
     or (select count(*) from v3.learner_study_requests where user_id = learner) <> 1 then
    raise exception 'Purge must remove only expired receipts and keep the underlying work';
  end if;
end $$;
rollback;
