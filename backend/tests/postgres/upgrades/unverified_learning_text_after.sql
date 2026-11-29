begin;
do $$
declare
  learner uuid := '35000000-0000-0000-0000-000000000000';
begin
  if not exists (select 1 from v3.learner_study_requests where user_id = learner and item_id = 'fixture.agent'
                   and reason is null and status = 'open')
     or not exists (select 1 from v3.learner_study_requests where user_id = learner and item_id = 'fixture.system'
                      and reason = 'scheduled_review')
     or not exists (select 1 from v3.learner_pronunciation_scores where user_id = learner and source = 'shadowing'
                      and pronunciation = 80 and accuracy = 91 and fluency = 77 and weak_words = '[]'::jsonb
                      and occurred_at = '2026-11-23T22:00:00Z') then
    raise exception 'Privacy migration must clear only unverified learner text';
  end if;

  insert into v3.learner_study_requests(user_id, language_code, kind, item_type, item_id, reason, created_by)
  values (learner, 'en', 'grammar_redo', 'grammar_point', 'fixture.stale', 'Old app payload', 'agent');
  if not exists (select 1 from v3.learner_study_requests where user_id = learner and item_id = 'fixture.stale'
                   and reason is null) then
    raise exception 'Older clients must still be able to create a request without persisting their reason';
  end if;

  insert into v3.learner_agent_consent(user_id, voice_consent) values (learner, true);
  perform v3.record_consented_pronunciation(learner, '{"language_code":"en","source":"word","pronunciation":84,
     "accuracy":94,"fluency":76,"weak_words":["reference"]}');
  if not exists (select 1 from v3.learner_pronunciation_scores where user_id = learner and source = 'word'
                   and weak_words = '["reference"]'::jsonb) then
    raise exception 'New consented pronunciation must retain verified reference labels';
  end if;
end $$;

delete from auth.users where id = '35000000-0000-0000-0000-000000000000';
commit;
