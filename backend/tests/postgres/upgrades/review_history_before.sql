-- Seed a disposable database immediately before 20261123102000_archive_legacy_reviews.sql.
insert into auth.users(id) values ('90a025a5-1309-4d27-bae8-100b391f0001');
insert into v3.profiles(id) values ('90a025a5-1309-4d27-bae8-100b391f0001') on conflict (id) do nothing;
insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
values ('90a025a5-1309-4d27-bae8-100b391f0002', 'en', 'vocabulary', 'review archive fixture',
        'review archive fixture', 'review archive fixture');

insert into v3.review_states(id, user_id, concept_id, language_code, review_mode)
values ('90a025a5-1309-4d27-bae8-100b391f0003', '90a025a5-1309-4d27-bae8-100b391f0001',
        '90a025a5-1309-4d27-bae8-100b391f0002', 'en', 'concept_to_meaning'),
       ('90a025a5-1309-4d27-bae8-100b391f0004', '90a025a5-1309-4d27-bae8-100b391f0001',
        '90a025a5-1309-4d27-bae8-100b391f0002', 'en', 'audio_to_text');

insert into v3.review_events(id, review_state_id, attempt_id, review_mode, rating,
                              previous_scheduling_state, resulting_scheduling_state)
values ('90a025a5-1309-4d27-bae8-100b391f0005', '90a025a5-1309-4d27-bae8-100b391f0003',
        '90a025a5-1309-4d27-bae8-100b391f0007', 'concept_to_meaning', 3, '{}', '{"reps":1}'),
       ('90a025a5-1309-4d27-bae8-100b391f0006', '90a025a5-1309-4d27-bae8-100b391f0004',
        null, 'audio_to_text', 2, '{}', '{"reps":1}');
