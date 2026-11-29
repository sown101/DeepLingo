begin;
do $$
declare
  learner uuid := gen_random_uuid();
  other_learner uuid := gen_random_uuid();
  word uuid := gen_random_uuid();
  original jsonb;
  repeated jsonb;
  day_before timestamptz := now() - interval '1 day';
begin
  insert into auth.users(id) values (learner), (other_learner);
  insert into v3.profiles(id) values (learner), (other_learner) on conflict (id) do nothing;
  insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
  values (word, 'en', 'vocabulary', 'audit atomic save', 'audit atomic save', 'audit atomic save');

  original := v3.save_learner_concept(learner, word, 'import', null, 'en', 'A2', 40, false);
  perform v3.save_learner_concept(other_learner, word, 'manual', null, 'en', null, 100, true);
  if original->>'status' <> 'active' or original->>'activated_at' is null then
    raise exception 'A new save must be active immediately';
  end if;
  update v3.saved_concepts set status = 'suspended', rung = 4, note = 'fixture note', activated_at = day_before
   where user_id = learner and concept_id = word;
  insert into v3.review_states(user_id, concept_id, language_code, review_mode, fsrs_state, due_at, version)
  values (learner, word, 'en', 'concept_to_meaning', 'review', day_before, 3);

  repeated := v3.save_learner_concept(learner, word, 'manual', null, 'en', 'B1', 100, true);
  if repeated->>'id' is distinct from original->>'id'
     or repeated->>'status' is distinct from 'suspended'
     or repeated->>'rung' is distinct from '4'
     or repeated->>'save_source' is distinct from 'import'
     or repeated->>'note' is distinct from 'fixture note'
     or repeated->>'level_label' is distinct from 'A2'
     or repeated->>'priority' is distinct from '100'
     or repeated->>'explicit' is distinct from 'true'
     or repeated->>'activated_at' is null or (repeated->>'activated_at')::timestamptz <> day_before
     or not exists (select 1 from v3.review_states where user_id = learner and concept_id = word
                       and version = 3 and due_at = day_before)
     or not exists (select 1 from v3.saved_concepts where user_id = other_learner and concept_id = word
                      and status = 'active' and rung = 0 and save_source = 'manual') then
    raise exception 'Repeat saves must preserve original evidence, scheduling, and other accounts';
  end if;

  if v3.save_learner_concept(learner, word, 'lookup', null, 'en', null, 20, false) is distinct from repeated then
    raise exception 'Repeating a save with lower priority must return the unchanged row';
  end if;
end $$;
rollback;
