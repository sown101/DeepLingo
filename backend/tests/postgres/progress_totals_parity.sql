-- Run on a disposable migrated database and pipe psql -XqAt output to:
-- python -m tests.postgres.progress_totals_parity
begin;

insert into auth.users(id) values ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e001'), ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e002');
insert into v3.profiles(id)
values ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e001'), ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e002')
on conflict (id) do nothing;

insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
values ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e003', 'en', 'vocabulary', 'progress fixture', 'progress fixture', 'progress fixture'),
       ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e004', 'zh', 'vocabulary', '测试', '测试', 'progress fixture');

insert into v3.saved_concepts(user_id, concept_id, language_code, status, explicit, activated_at)
values ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e001', '7c942afc-d9a0-49a7-b3ac-7e9d6e44e003', 'en', 'active', true, '2026-11-22T17:45Z'),
       ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e001', '7c942afc-d9a0-49a7-b3ac-7e9d6e44e004', 'zh', 'suspended', true, '2026-11-22T17:45Z');

insert into v3.review_states(user_id, concept_id, language_code, review_mode, fsrs_state, due_at)
values ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e001', '7c942afc-d9a0-49a7-b3ac-7e9d6e44e003', 'en', 'concept_to_meaning', 'review', '2026-11-22T17:45Z'),
       ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e001', '7c942afc-d9a0-49a7-b3ac-7e9d6e44e004', 'zh', 'concept_to_meaning', 'new', '2026-11-22T17:45Z');

insert into v3.learner_activity_log(user_id, client_event_id, occurred_at, language_code, kind, outcome,
                                   item_type, item_id, source_type, source_id, detail)
values ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e001', 'parity:1', '2026-11-22T16:59Z', 'en',
        'speaking_session', 'done', null, null, null, null, '{"seconds":90}'),
       ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e001', 'parity:2', '2026-11-22T17:01Z', 'en',
        'shadowing', 'partial', null, null, 'video_region', 'region-1', '{}'),
       ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e001', 'parity:3', '2026-11-22T17:45Z', 'zh',
        'grammar_exercise', 'correct', 'grammar_point', 'grammar-1', null, null, '{}'),
       ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e001', 'parity:4', '2025-11-22T17:45Z', 'en',
        'grammar_lesson', 'done', 'grammar_point', 'grammar-old', null, null, '{}'),
       ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e002', 'parity:5', '2026-11-22T17:45Z', 'en',
        'grammar_lesson', 'done', 'grammar_point', 'grammar-foreign', null, null, '{}');

insert into v3.learner_pronunciation_scores(user_id, occurred_at, language_code, source,
                                            pronunciation, accuracy, fluency, weak_words)
values ('7c942afc-d9a0-49a7-b3ac-7e9d6e44e001', '2026-11-22T17:45Z', 'en', 'shadowing', 85, 80, 90, '["fixture"]');

select v3.learner_progress_totals('7c942afc-d9a0-49a7-b3ac-7e9d6e44e001', language, '2026-11-22T17:45Z', 420)
  from (values (1, null), (2, 'en'), (3, 'zh')) as filters(position, language)
 order by position;

rollback;
