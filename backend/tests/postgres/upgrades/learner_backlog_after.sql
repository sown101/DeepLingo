begin;
do $$
declare
  learner uuid := '36000000-0000-0000-0000-000000000000';
  word uuid := '36000000-0000-0000-0000-000000000001';
begin
  if not exists (select 1 from v3.saved_concepts where user_id = learner and concept_id = word
                   and status = 'active' and activated_at = created_at and rung = 2 and explicit)
     or exists (select 1 from information_schema.columns where table_schema = 'v3'
                  and table_name = 'user_language_preferences' and column_name = 'daily_new_limit') then
    raise exception 'Removing backlog must keep words active and preserve usage rungs';
  end if;

  begin
    update v3.saved_concepts set status = 'backlog' where user_id = learner and concept_id = word;
    raise exception 'The retired status must be rejected';
  exception when check_violation then null;
  end;

  perform v3.upsert_language_profile(learner, 'en', 'vi', '{"daily_new_limit":1}');
  if not exists (select 1 from v3.user_language_preferences where user_id = learner and language_code = 'en'
                   and is_primary and declared_level = 'A2') then
    raise exception 'Old clients must still be able to update their language profile safely';
  end if;
end $$;

delete from auth.users where id = '36000000-0000-0000-0000-000000000000';
delete from v3.concepts where id = '36000000-0000-0000-0000-000000000001';
commit;
