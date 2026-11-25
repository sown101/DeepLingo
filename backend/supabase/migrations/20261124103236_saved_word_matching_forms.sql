-- A lightweight shortlist. The application's trusted occurrence lookup is the final check.
create function v3.saved_word_matching_forms(p_user_id uuid, p_language_code text, p_after uuid default null)
returns table (concept_id uuid, canonical_text text, variants text[])
language sql stable security invoker set search_path = '' as $$
  with owned_words as materialized (
    select c.id, c.canonical_text
      from v3.saved_concepts s
      join v3.concepts c on c.id = s.concept_id and c.language_code = s.language_code
     where s.user_id = p_user_id and s.language_code = p_language_code
       and s.status in ('active', 'suspended') and (p_after is null or s.concept_id > p_after)
     order by s.concept_id
     limit 500
  )
  select word.id, word.canonical_text,
         coalesce(array_agg(distinct occurrence.evidence_text order by occurrence.evidence_text)
           filter (where occurrence.evidence_text is not null), array[]::text[])
    from owned_words word
    left join v3.learning_objects occurrence on occurrence.concept_id = word.id
     and exists (select 1 from v3.learner_videos library
                  where library.user_id = p_user_id and library.video_id = occurrence.video_id)
   group by word.id, word.canonical_text
   order by word.id
$$;

revoke all on function v3.saved_word_matching_forms(uuid, text, uuid) from public, anon, authenticated;
grant execute on function v3.saved_word_matching_forms(uuid, text, uuid) to service_role;
