begin;

do $$
declare
  learner uuid := gen_random_uuid();
  word uuid := gen_random_uuid();
  other_word uuid := gen_random_uuid();
  card uuid := gen_random_uuid();
  speaking uuid := gen_random_uuid();
  reviewed timestamptz := now();
  used_at timestamptz := now() + interval '1 minute';
  base jsonb;
  transition jsonb;
  answer jsonb := '{"client_event_id":"review:audit","language_code":"en","kind":"flashcard","outcome":"correct"}';
  lesson jsonb;
  review_result jsonb;
  speaking_result text;
begin
  insert into auth.users(id) values (learner);
  insert into v3.profiles(id) values (learner) on conflict do nothing;
  insert into v3.learner_agent_consent(user_id, voice_consent) values (learner, true);
  insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
    values (word, 'en', 'vocabulary', 'fixture', 'fixture', 'audit fixture'),
           (other_word, 'en', 'vocabulary', 'second fixture', 'second fixture', 'audit fixture');
  insert into v3.saved_concepts(user_id, concept_id, language_code, status, explicit, activated_at)
    values (learner, word, 'en', 'active', true, now()), (learner, other_word, 'en', 'active', true, now());

  base := jsonb_build_object('review_state_id', card, 'user_id', learner, 'concept_id', word,
                             'review_mode', 'concept_to_meaning', 'version', 0, 'fsrs_state', 'new',
                             'reps', 0, 'lapses', 0, 'elapsed_days', 0, 'scheduled_days', 0,
                             'stability', 2.5, 'difficulty', 5.0);
  transition := jsonb_build_object('create', true, 'previous', base,
    'next', base || jsonb_build_object('fsrs_state', 'learning', 'step', 1, 'version', 1, 'reps', 1,
                                       'due_at', reviewed + interval '10 minutes', 'last_reviewed_at', reviewed),
    'event', jsonb_build_object('review_state_id', card, 'review_mode', 'concept_to_meaning', 'rating', 3,
                                'provenance', 'review_answer', 'reviewed_at', reviewed,
                                'previous_scheduling_state', base, 'resulting_scheduling_state', base || '{"fsrs_state":"learning","step":1}'::jsonb));
  review_result := v3.submit_review_answer(learner, word, transition, answer);
  if review_result->>'status' is distinct from 'applied'
     or (select step from v3.review_states where id = card) is distinct from 1 then
    raise exception 'Review RPC must persist the short-term step (%).', review_result->>'status';
  end if;
  if v3.submit_review_answer(learner, other_word, null, answer)->>'status' is distinct from 'event_conflict' then
    raise exception 'A review event cannot be replayed against another word';
  end if;
  if v3.submit_review_answer(learner, word, null, answer)->>'status' is distinct from 'duplicate' then
    raise exception 'A retry of the same review must keep the stored result';
  end if;

  insert into v3.speaking_sessions(id, user_id, language_code, context_key, targets, status, events, occurred_at, expires_at)
    values (speaking, learner, 'en', 'audit', jsonb_build_array(jsonb_build_object('concept_id', word)), 'projecting',
            jsonb_build_array(jsonb_build_object('concept_id', word, 'kind', 'spontaneous_use')),
            reviewed, reviewed + interval '15 minutes');
  insert into v3.target_events(user_id, concept_id, kind, outcome, event_key, occurred_at)
    values (learner, word, 'spontaneous_use', 'correct', 'l2:' || speaking || ':' || word, used_at);
  transition := jsonb_build_object('create', false, 'previous', transition->'next',
    'next', base || jsonb_build_object('fsrs_state', 'review', 'step', null, 'version', 2, 'reps', 2,
                                       'due_at', used_at + interval '1 day', 'last_reviewed_at', used_at),
    'event', (transition->'event') || jsonb_build_object('provenance', 'speaking_use', 'reviewed_at', used_at));
  speaking_result := v3.commit_speaking_review(speaking, learner, word, transition);
  if speaking_result is distinct from 'applied'
     or not exists (select 1 from v3.review_states where id = card and fsrs_state = 'review' and step is null) then
    raise exception 'Speaking RPC must clear the prior step on graduation (%).', speaking_result;
  end if;

  insert into v3.learner_study_requests(user_id, language_code, kind, item_type, item_id, created_by)
    values (learner, 'en', 'pronunciation_retry', 'concept', word::text, 'system'),
           (learner, 'en', 'word_review', 'concept', word::text, 'system');
  perform v3.submit_review_answer(learner, word, null,
    answer || '{"client_event_id":"review:pronunciation","kind":"pronunciation"}');
  if (select kind from v3.learner_study_requests where user_id = learner and status = 'open')
      is distinct from 'word_review' then
    raise exception 'Correct pronunciation must close only the pronunciation request';
  end if;
  update v3.learner_agent_consent set voice_consent = false where user_id = learner;
  if v3.submit_review_answer(learner, word, null,
      answer || '{"client_event_id":"review:pronunciation-revoked","kind":"pronunciation"}')->>'status'
      is distinct from 'voice_consent_required' then
    raise exception 'Review pronunciation must consult current consent before committing';
  end if;

  update v3.review_states set due_at = reviewed where id = card;
  update v3.saved_concepts set status = 'suspended' where user_id = learner and concept_id = word;
  if (v3.learner_profile_metrics(learner, 'en', reviewed)->>'due_now')::int is distinct from 0
     or (v3.learner_progress_totals(learner, 'en', reviewed, 0)->'cards'->0->>'due')::int is distinct from 0 then
    raise exception 'Suspended words must be excluded from the due counters';
  end if;

  begin
    insert into v3.learner_activity_log(user_id, language_code, client_event_id, kind, item_type, outcome)
      values (learner, 'en', 'audit:incomplete', 'lookup', 'segment', 'done');
    raise exception 'The database accepted a missing item ID';
  exception when check_violation then null;
  end;

  lesson := v3.record_grammar_lesson(learner, 'en', 'en.audit-first', 'grammar_lesson:audit');
  if v3.record_grammar_lesson(learner, 'en', 'en.audit-first', 'grammar_lesson:audit')->'lesson_learned_at'
      is distinct from lesson->'lesson_learned_at'
     or v3.record_grammar_lesson(learner, 'en', 'en.audit-other', 'grammar_lesson:audit')->>'status'
      is distinct from 'event_conflict'
     or (select count(*) from v3.learner_grammar_progress where user_id = learner) <> 1 then
    raise exception 'A repeated lesson event may only return the original progress';
  end if;

  begin
    perform v3.load_curriculum_level('{"units":[],"grammar":[]}');
    raise exception 'The database accepted an empty level';
  exception when invalid_parameter_value then null;
  end;
  begin
    perform v3.load_curriculum_level('{"grammar":[]}');
    raise exception 'The database accepted a missing list of units';
  exception when invalid_parameter_value then null;
  end;
end $$;

rollback;

