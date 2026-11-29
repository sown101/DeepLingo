-- Link old concepts only when every occurrence supports the same extant dictionary sense.
-- Concept IDs and all learner-owned references stay as they were.
create function v3.link_verified_legacy_dictionary_senses()
returns integer language plpgsql security invoker set search_path = '' as $$
declare linked integer;
begin
  with candidates as materialized (
    select object.id, concept.id as concept_id, concept.language_code, concept.sense_key,
           object.raw_ai_diagnostics as diagnostics,
           track.id is not null and object.start_codepoint is not null
             and substr(segment.text, object.start_codepoint + 1, object.end_codepoint - object.start_codepoint)
                 = object.evidence_text as trusted
      from v3.learning_objects object
      join v3.concepts concept on concept.id = object.concept_id
      join v3.transcript_segments segment on segment.id = object.transcript_segment_id
      left join v3.video_transcripts track on track.id = segment.transcript_id and track.video_id = object.video_id
                                          and track.language_code = concept.language_code and track.is_original
     where concept.type <> 'grammar'
       and concept.metadata->>'dictionary_sense_id' is null
       and concept.metadata->>'dictionary_entry_id' is null
  ), verified as (
    select distinct candidate.id, candidate.concept_id, dictionary.id::text as entry_id, sense->>'sense_id' as sense_id
      from candidates candidate
      join v3.concept_dictionary_links link on link.concept_id = candidate.concept_id
      join v3.dictionary_entries dictionary on dictionary.id = link.dictionary_entry_id
                                            and dictionary.language_code = candidate.language_code
      cross join lateral (
        select value as entry from jsonb_each(case when jsonb_typeof(candidate.diagnostics->'enrichments') = 'object'
                                                   then candidate.diagnostics->'enrichments' else '{}'::jsonb end)
        union all select candidate.diagnostics->'enrichment'
      ) enriched
      cross join lateral jsonb_array_elements(dictionary.definitions) sense
     where candidate.trusted
       and enriched.entry->>'concept_id' = candidate.concept_id::text
       and enriched.entry->>'concept_sense_key' = candidate.sense_key
       and enriched.entry->>'source_language_code' = candidate.language_code
       and enriched.entry->>'meaning_provenance' = 'translated_from_sense'
       and enriched.entry->'dictionary_sense'->>'dictionary_entry_id' = dictionary.id::text
       and enriched.entry->'dictionary_sense'->>'sense_id' = sense->>'sense_id'
       and nullif(btrim(sense->>'text'), '') is not null
       and not coalesce(jsonb_typeof(sense->'form_of') = 'array' and sense->'form_of' <> '[]'::jsonb, false)
  ), unanimous as (
    select concept_id, min(entry_id) as entry_id, min(sense_id) as sense_id,
           count(distinct id) as grounded_count
      from verified
     group by concept_id
    having count(distinct (entry_id, sense_id)) = 1
  ), occurrence_count as (
    select concept_id, count(*) as total from candidates group by concept_id
  )
  update v3.concepts concept
     set metadata = concept.metadata || jsonb_build_object(
       'dictionary_entry_id', unanimous.entry_id, 'dictionary_sense_id', unanimous.sense_id,
       'dictionary_sense_verified_from', 'legacy_occurrences'
     )
    from unanimous join occurrence_count using (concept_id)
   where concept.id = unanimous.concept_id and unanimous.grounded_count = occurrence_count.total
     and concept.metadata->>'dictionary_sense_id' is null and concept.metadata->>'dictionary_entry_id' is null;
  get diagnostics linked = row_count;
  return linked;
end $$;

revoke all on function v3.link_verified_legacy_dictionary_senses() from public, anon, authenticated;
grant execute on function v3.link_verified_legacy_dictionary_senses() to service_role;
select v3.link_verified_legacy_dictionary_senses();

create index concept_verified_legacy_sense_idx on v3.concepts
  (language_code, normalized_text, (metadata->>'dictionary_entry_id'), (metadata->>'dictionary_sense_id'))
  where metadata->>'dictionary_sense_verified_from' = 'legacy_occurrences';
