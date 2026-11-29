do $$
declare
  learner constant uuid := '90a025a5-1309-4d27-bae8-100b391f0001';
  word constant uuid := '90a025a5-1309-4d27-bae8-100b391f0002';
  live_card constant uuid := '90a025a5-1309-4d27-bae8-100b391f0003';
  old_card constant uuid := '90a025a5-1309-4d27-bae8-100b391f0004';
  archived_attempt constant uuid := '90a025a5-1309-4d27-bae8-100b391f0007';
begin
  if (select count(*) from v3.review_history_archive where user_id = learner) <> 3
     or not exists (
       select 1 from v3.review_history_archive where user_id = learner and entity = 'review_event'
         and (snapshot->>'attempt_id')::uuid = archived_attempt and snapshot->'resulting_scheduling_state' = '{"reps":1}'
     ) or not exists (
       select 1 from v3.review_history_archive where user_id = learner and entity = 'review_state'
         and original_id = old_card and snapshot->>'review_mode' = 'audio_to_text'
     ) or not exists (select 1 from v3.review_events where review_state_id = live_card)
     or exists (select 1 from v3.review_states where id = old_card)
     or exists (select 1 from v3.review_events where review_state_id = old_card)
     or exists (select 1 from information_schema.columns
                 where table_schema = 'v3' and table_name = 'review_events' and column_name = 'attempt_id') then
    raise exception 'Review history archive must retain snapshots without deleting active review events';
  end if;
  begin
    insert into v3.review_states(user_id, concept_id, language_code, review_mode)
    values (learner, word, 'en', 'audio_to_text');
    raise exception 'A retired mode can still create an active card';
  exception when check_violation then null;
  end;
  if has_table_privilege('authenticated', 'v3.review_history_archive', 'select') then
    raise exception 'Archived review history must remain private';
  end if;
end
$$;
