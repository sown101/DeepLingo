begin;
do $$
declare
  learner uuid := gen_random_uuid();
  another uuid := gen_random_uuid();
  concept uuid := gen_random_uuid();
  first_token uuid;
  replacement uuid;
  personal_token uuid;
  global_image jsonb := '{"image_url":"https://fixture.invalid/default","search_term":"harbour","result_index":0}';
  private_image jsonb := '{"image_url":"https://fixture.invalid/private","search_term":"harbour","result_index":1}';
begin
  insert into auth.users(id) values (learner), (another);
  insert into v3.profiles(id) values (learner), (another) on conflict (id) do nothing;
  insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
  values (concept, 'en', 'vocabulary', 'audit image claim', 'audit image claim', 'audit image claim');

  first_token := v3.claim_concept_image_search(concept, null);
  personal_token := v3.claim_concept_image_search(concept, learner);
  if first_token is null or personal_token is null
     or v3.claim_concept_image_search(concept, null) is not null
     or v3.claim_concept_image_search(concept, another) is null then
    raise exception 'Default searches share one claim and learners have independent personal claims';
  end if;

  update v3.concept_image_search_leases set expires_at = clock_timestamp() - interval '1 second'
    where concept_id = concept and user_id is null;
  replacement := v3.claim_concept_image_search(concept, null);
  perform v3.release_concept_image_search(concept, null, first_token);
  if replacement is null or replacement = first_token
     or v3.store_claimed_concept_image(concept, null, first_token, private_image) is not null
     or v3.store_claimed_concept_image(concept, null, replacement, global_image)->>'image_url'
         is distinct from global_image->>'image_url'
     or v3.store_claimed_concept_image(concept, learner, personal_token, private_image)->>'image_url'
         is distinct from private_image->>'image_url'
     or exists (select 1 from v3.learner_concept_images where user_id = another and concept_id = concept) then
    raise exception 'Expired workers must be fenced and a refresh must affect only its owner';
  end if;
end $$;
rollback;
