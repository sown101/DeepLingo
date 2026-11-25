begin;
create function pg_temp.delay_study_request() returns trigger language plpgsql as $$
begin
  perform pg_sleep(0.2);
  return new;
end $$;

create trigger test_delay_study_request before insert on v3.learner_study_requests
  for each row execute function pg_temp.delay_study_request();

do $$
declare
  learner uuid := gen_random_uuid();
  first jsonb;
  again jsonb;
  cutoff timestamptz := clock_timestamp() - interval '7 days';
begin
  insert into auth.users(id) values (learner);
  insert into v3.profiles(id) values (learner) on conflict (id) do nothing;
  begin
    perform v3.create_timed_study_request(learner, 'en', 'grammar_redo', 'grammar_point', 'grammar-fixture',
                                         null, 'agent', cutoff, clock_timestamp() + interval '100 milliseconds');
    raise exception 'A study request was committed after its deadline';
  exception when sqlstate '57014' then null;
  end;
  if exists (select 1 from v3.learner_study_requests where user_id = learner) then
    raise exception 'A timed-out study request remained open';
  end if;

  first := v3.create_timed_study_request(learner, 'en', 'grammar_redo', 'grammar_point', 'grammar-fixture',
                                       null, 'agent', cutoff, clock_timestamp() + interval '5 seconds');
  again := v3.create_timed_study_request(learner, 'en', 'grammar_redo', 'grammar_point', 'grammar-fixture',
                                       null, 'agent', cutoff, clock_timestamp() + interval '5 seconds');
  if first->>'created' is distinct from 'true' or again->>'created' is distinct from 'false'
     or first->'request'->>'id' is distinct from again->'request'->>'id' then
    raise exception 'A repeated study request created a second row';
  end if;
end
$$;
rollback;
