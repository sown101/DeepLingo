begin;
create function pg_temp.delay_plan_proposal() returns trigger language plpgsql as $$
begin
  if new.kind = 'my_words' then perform pg_sleep(0.2); end if;
  return new;
end
$$;

create trigger test_delay_plan_proposal before insert on v3.companion_proposals
  for each row execute function pg_temp.delay_plan_proposal();

do $$
declare
  learner uuid := gen_random_uuid();
  stranger uuid := gen_random_uuid();
  plan uuid;
  edits jsonb;
  item uuid;
  draft jsonb := '{"kind":"my_words","minutes":5,"reason":"Fixture"}';
begin
  insert into auth.users(id) values (learner), (stranger);
  insert into v3.profiles(id) values (learner), (stranger) on conflict (id) do nothing;
  insert into v3.companion_plans(user_id, language_code, plan_day, intro, text_source)
    values (learner, 'en', current_date, 'Fixture', 'template') returning id into plan;

  begin
    perform v3.commit_timed_companion_plan_edit(learner, plan, null, 'added', 'open', draft,
                                              clock_timestamp() + interval '100 milliseconds');
    raise exception 'An edit completed after its deadline';
  exception when sqlstate '57014' then null;
  end;
  if exists (select 1 from v3.companion_proposals where plan_id = plan) then
    raise exception 'A timeout left behind a proposal';
  end if;

  edits := v3.commit_timed_companion_plan_edit(learner, plan, null, 'added', 'open', draft,
                                              clock_timestamp() + interval '5 seconds');
  item := (edits->>'item_id')::uuid;
  if not exists (select 1 from v3.companion_proposals where id = item and agent_edit_id = (edits->>'edit_id')::uuid) then
    raise exception 'A successful edit did not commit the draft and undo ID together';
  end if;
  if v3.commit_timed_companion_plan_edit(stranger, plan, item, 'removed', 'open', null,
                                       clock_timestamp() + interval '5 seconds') is not null then
    raise exception 'Another learner changed the plan';
  end if;
  if not v3.undo_companion_plan_edit(learner, item, (edits->>'edit_id')::uuid, 'added') then
    raise exception 'The successful edit cannot be undone';
  end if;
  if has_function_privilege('authenticated',
      'v3.commit_timed_companion_plan_edit(uuid,uuid,uuid,text,text,jsonb,timestamptz)', 'execute') then
    raise exception 'A frontend role can call the plan editor directly';
  end if;
end
$$;
rollback;
