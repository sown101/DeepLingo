begin;
do $$
declare
  learner uuid := gen_random_uuid();
  another uuid := gen_random_uuid();
  word uuid := gen_random_uuid();
begin
  insert into auth.users(id) values (learner), (another);
  insert into v3.profiles(id) values (learner), (another) on conflict (id) do nothing;
  insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
    values (word, 'en', 'vocabulary', 'private image fixture', 'private image fixture', 'private image fixture');
  insert into v3.concept_images(concept_id, image_url, search_term)
    values (word, 'https://fixtures.invalid/default', 'fixture');
  insert into v3.learner_concept_images(user_id, concept_id, image_url, search_term)
    values (learner, word, 'https://fixtures.invalid/private', 'fixture');
  if (select image_url from v3.concept_images where concept_id = word) <> 'https://fixtures.invalid/default'
     or exists (select 1 from v3.learner_concept_images where user_id = another and concept_id = word)
     or has_table_privilege('authenticated', 'v3.learner_concept_images', 'select') then
    raise exception 'A personal image must be isolated from the default and other learners';
  end if;
  delete from v3.profiles where id = learner;
  if exists (select 1 from v3.learner_concept_images where user_id = learner)
     or not exists (select 1 from v3.concept_images where concept_id = word) then
    raise exception 'Deleting an account must delete only its image override';
  end if;
end
$$;
rollback;
