begin;
do $$
declare
  concept uuid := gen_random_uuid();
  first_token uuid;
  replacement uuid;
  refresh_token uuid;
  saved jsonb;
  initial_image jsonb := '{"image_url":"https://fixture.invalid/default","search_term":"harbour","result_index":0}';
  refreshed_image jsonb := '{"image_url":"https://fixture.invalid/next","search_term":"harbour","result_index":1}';
begin
  insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
  values (concept, 'en', 'vocabulary', 'audit image claim', 'audit image claim', 'audit image claim');

  first_token := v3.claim_concept_image_search(concept);
  if first_token is null or v3.claim_concept_image_search(concept) is not null then
    raise exception 'All searches for a concept must share one claim';
  end if;

  update v3.concept_image_search_leases set expires_at = clock_timestamp() - interval '1 second'
    where concept_id = concept;
  replacement := v3.claim_concept_image_search(concept);
  perform v3.release_concept_image_search(concept, first_token);
  if replacement is null or replacement = first_token
     or v3.store_claimed_concept_image(concept, first_token, refreshed_image) is not null
     or v3.store_claimed_concept_image(concept, replacement, initial_image)->>'image_url'
         is distinct from initial_image->>'image_url' then
    raise exception 'Expired workers must be fenced';
  end if;
  perform v3.release_concept_image_search(concept, replacement);
  refresh_token := v3.claim_concept_image_search(concept);
  saved := v3.store_claimed_concept_image(concept, refresh_token, refreshed_image);
  if saved->>'image_url' is distinct from refreshed_image->>'image_url'
     or (select image_url from v3.concept_images where concept_id = concept)
       is distinct from refreshed_image->>'image_url' then
    raise exception 'A refresh must replace the shared image';
  end if;
end $$;
rollback;
