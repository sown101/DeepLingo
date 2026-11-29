begin;

insert into auth.users(id) values ('35000000-0000-0000-0000-000000000000');
insert into v3.profiles(id) values ('35000000-0000-0000-0000-000000000000') on conflict (id) do nothing;
insert into v3.learner_study_requests(user_id, language_code, kind, item_type, item_id, reason, created_by)
values
  ('35000000-0000-0000-0000-000000000000', 'en', 'grammar_redo', 'grammar_point', 'fixture.agent',
   'Old free-text reason', 'agent'),
  ('35000000-0000-0000-0000-000000000000', 'en', 'grammar_redo', 'grammar_point', 'fixture.system',
   'scheduled_review', 'system');
insert into v3.learner_pronunciation_scores(user_id, language_code, source, pronunciation, accuracy, fluency,
                                             weak_words, occurred_at)
values ('35000000-0000-0000-0000-000000000000', 'en', 'shadowing', 80, 91, 77,
        '["old unverified label"]', '2026-11-23T22:00:00Z');

commit;
