begin;
do $$
declare
  learner uuid := gen_random_uuid();
  score jsonb := '{"language_code":"en","source":"word","pronunciation":82,"accuracy":91,"fluency":77}';
  spoken jsonb;
  typed jsonb;
  stored boolean;
begin
  insert into auth.users(id) values (learner);
  insert into v3.profiles(id) values (learner) on conflict (id) do nothing;
  insert into v3.learner_agent_consent(user_id, voice_consent) values (learner, true);
  spoken := jsonb_build_object('user_id', learner, 'language_code', 'en', 'client_event_id', 'fixture:voice',
                              'kind', 'speaking_turn', 'outcome', 'done', 'detail', '{"channel":"voice"}'::jsonb);
  typed := spoken || '{"client_event_id":"fixture:text","detail":{"channel":"text"}}';

  stored := v3.record_consented_pronunciation(learner, score);
  if not stored
     or not exists (select 1 from v3.learner_pronunciation_scores where user_id = learner and source = 'word') then
    raise exception 'Consent must allow recording scored word practice';
  end if;

  update v3.learner_agent_consent set voice_consent = false where user_id = learner;
  if v3.record_consented_pronunciation(learner, score)
     or v3.record_consented_speech_activity(spoken, null)
     or not v3.record_activity_with_closure(typed, null)
     or (select count(*) from v3.learner_pronunciation_scores where user_id = learner) <> 1
     or exists (select 1 from v3.learner_activity_log where user_id = learner and client_event_id = 'fixture:voice') then
    raise exception 'Revocation must stop writes from audio without disabling text activity';
  end if;
end
$$;
rollback;
