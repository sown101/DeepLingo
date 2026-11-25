begin;
insert into auth.users(id) values ('36000000-0000-0000-0000-000000000000');
insert into v3.profiles(id) values ('36000000-0000-0000-0000-000000000000') on conflict (id) do nothing;
insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
values ('36000000-0000-0000-0000-000000000001', 'en', 'vocabulary', 'audit backlog fixture',
        'audit backlog fixture', 'audit backlog fixture');
insert into v3.saved_concepts(user_id, concept_id, language_code, status, save_source, explicit, rung, created_at)
values ('36000000-0000-0000-0000-000000000000', '36000000-0000-0000-0000-000000000001', 'en',
        'backlog', 'manual', true, 2, '2026-11-23T09:00:00Z');
select v3.upsert_language_profile('36000000-0000-0000-0000-000000000000', 'en', 'vi',
                                 '{"declared_level":"A2","daily_new_limit":34}');
commit;
