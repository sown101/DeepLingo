begin;
do $$
declare
  learner uuid := gen_random_uuid();
  other_learner uuid := gen_random_uuid();
  word uuid := gen_random_uuid();
  expected text := repeat('reference ', 120);
  receipt jsonb;
  original_log jsonb;
  response jsonb;
begin
  insert into auth.users(id) values (learner), (other_learner);
  insert into v3.profiles(id) values (learner), (other_learner) on conflict (id) do nothing;
  insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
    values (word, 'en', 'vocabulary', 'audit receipt', 'audit receipt', 'audit receipt');
  insert into v3.saved_concepts(user_id, concept_id, language_code, status, explicit, activated_at)
    values (learner, word, 'en', 'active', true, now()), (other_learner, word, 'en', 'active', true, now());

  receipt := jsonb_build_object('fingerprint', repeat('a', 64), 'expected', expected);
  original_log := '{"client_event_id":"review:receipt-fixture","language_code":"en","kind":"choice",
    "source_id":"pass-a","outcome":"correct","detail":{"grade":"good","correct":true}}';
  response := v3.submit_review_answer_with_receipt(learner, word, null, original_log, receipt);
  if response->>'status' <> 'graded' then
    raise exception 'Graded answer must write the receipt';
  end if;
  response := v3.submit_review_answer_with_receipt(learner, word, null, original_log, receipt);
  if response->>'status' <> 'duplicate' or response->'review_receipt'->>'expected' is distinct from expected
     or response->>'outcome' <> 'correct' then
    raise exception 'Retry must return the exact stored result and full expected text';
  end if;

  if v3.submit_review_answer_with_receipt(learner, word, null, original_log,
      receipt || jsonb_build_object('fingerprint', repeat('b', 64)))->>'status' <> 'event_conflict'
     or v3.submit_review_answer_with_receipt(learner, word, null,
      original_log || '{"source_id":"pass-b"}'::jsonb, receipt)->>'status' <> 'event_conflict' then
    raise exception 'Changing an answer or pass must be rejected';
  end if;
  if v3.submit_review_answer_with_receipt(other_learner, word, null, original_log, receipt)->>'status' <> 'graded'
     or (select count(*) from v3.learner_activity_log where user_id = learner
           and client_event_id = 'review:receipt-fixture') <> 1 then
    raise exception 'Learners must have independent receipt keys';
  end if;

  original_log := original_log || '{"client_event_id":"review:legacy-fixture"}'::jsonb;
  perform v3.submit_review_answer(learner, word, null, original_log);
  if v3.submit_review_answer_with_receipt(learner, word, null, original_log, receipt)->>'status' <> 'event_conflict' then
    raise exception 'A legacy row cannot supply the identity of a past answer';
  end if;
  if has_function_privilege('authenticated', 'v3.submit_review_answer_with_receipt(uuid,uuid,jsonb,jsonb,jsonb)',
                            'execute') then
    raise exception 'Learner clients cannot call the internal commit RPC';
  end if;
end $$;
rollback;
