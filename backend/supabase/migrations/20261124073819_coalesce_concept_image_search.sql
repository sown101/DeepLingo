create table v3.concept_image_search_leases (
  concept_id uuid not null references v3.concepts(id) on delete cascade,
  user_id uuid references v3.profiles(id) on delete cascade,
  token uuid not null,
  expires_at timestamptz not null,
  unique nulls not distinct (concept_id, user_id)
);
create index concept_image_search_leases_user_idx on v3.concept_image_search_leases(user_id) where user_id is not null;
alter table v3.concept_image_search_leases enable row level security;
revoke all on v3.concept_image_search_leases from public, anon, authenticated;
grant select, insert, update, delete on v3.concept_image_search_leases to service_role;

create function v3.claim_concept_image_search(p_concept_id uuid, p_user_id uuid)
returns uuid language sql security invoker set search_path = '' as $$
  insert into v3.concept_image_search_leases(concept_id, user_id, token, expires_at)
  values (p_concept_id, p_user_id, gen_random_uuid(), clock_timestamp() + interval '30 seconds')
  on conflict (concept_id, user_id) do update
     set token = excluded.token, expires_at = excluded.expires_at
   where concept_image_search_leases.expires_at <= clock_timestamp()
  returning token;
$$;

create function v3.release_concept_image_search(p_concept_id uuid, p_user_id uuid, p_token uuid)
returns void language sql security invoker set search_path = '' as $$
  delete from v3.concept_image_search_leases
   where concept_id = p_concept_id and user_id is not distinct from p_user_id and token = p_token;
$$;

create function v3.store_claimed_concept_image(p_concept_id uuid, p_user_id uuid, p_token uuid, p_image jsonb)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  img v3.concept_images%rowtype := jsonb_populate_record(null::v3.concept_images, p_image);
  saved jsonb;
begin
  perform 1 from v3.concept_image_search_leases
   where concept_id = p_concept_id and user_id is not distinct from p_user_id
     and token = p_token and expires_at > clock_timestamp()
   for update;
  if not found then return null; end if;

  if p_user_id is null then
    insert into v3.concept_images(concept_id, image_url, thumbnail_url, title, creator, license,
                                    source_url, search_term, result_index)
      values (p_concept_id, img.image_url, img.thumbnail_url, img.title, img.creator, img.license,
              img.source_url, img.search_term, img.result_index)
      on conflict (concept_id) do nothing;
    select to_jsonb(i) into saved from v3.concept_images i where concept_id = p_concept_id;
  else
    insert into v3.learner_concept_images as i(user_id, concept_id, image_url, thumbnail_url, title, creator,
                                               license, source_url, search_term, result_index)
      values (p_user_id, p_concept_id, img.image_url, img.thumbnail_url, img.title, img.creator, img.license,
              img.source_url, img.search_term, img.result_index)
      on conflict (user_id, concept_id) do update set
        image_url = excluded.image_url, thumbnail_url = excluded.thumbnail_url, title = excluded.title,
        creator = excluded.creator, license = excluded.license, source_url = excluded.source_url,
        search_term = excluded.search_term, result_index = excluded.result_index, updated_at = now()
      returning to_jsonb(i) into saved;
  end if;
  return saved;
end $$;

revoke all on function v3.claim_concept_image_search(uuid, uuid) from public, anon, authenticated;
revoke all on function v3.release_concept_image_search(uuid, uuid, uuid) from public, anon, authenticated;
revoke all on function v3.store_claimed_concept_image(uuid, uuid, uuid, jsonb) from public, anon, authenticated;
grant execute on function v3.claim_concept_image_search(uuid, uuid) to service_role;
grant execute on function v3.release_concept_image_search(uuid, uuid, uuid) to service_role;
grant execute on function v3.store_claimed_concept_image(uuid, uuid, uuid, jsonb) to service_role;
