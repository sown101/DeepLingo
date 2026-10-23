-- Read-only M1 editorial snapshot. Shared content only; no learner rows.
with inventory as (
 select lo.id::text as learning_object_id, lo.video_id, lo.transcript_segment_id,
        lo.evidence_text as target_form, lo.start_codepoint,lo.end_codepoint,
        lo.previous_context,lo.next_context, s.text as sentence,
        to_jsonb(c) as concept,
        coalesce(lo.raw_ai_diagnostics->'enrichments'->'vi',lo.raw_ai_diagnostics->'enrichment') as enrichment
 from v3.learning_objects lo join v3.concepts c on c.id=lo.concept_id
 left join v3.transcript_segments s on s.id=lo.transcript_segment_id
), classified as (
 select i.*,case
  when enrichment is null or jsonb_typeof(enrichment)<>'object' then 'missing_enrichment'
  when enrichment->>'concept_id' is distinct from concept->>'id'
    or enrichment->>'concept_sense_key' is distinct from concept->>'sense_key'
    or enrichment->>'source_language_code' is distinct from concept->>'language_code'
    or enrichment->>'target_language_code' is distinct from 'vi' then 'stale_or_wrong_identity'
  when enrichment->>'meaning_provenance' is distinct from 'translated_from_sense'
    or nullif(trim(enrichment->>'contextual_meaning'),'') is null then 'unverified_meaning'
  when not exists (
   select 1 from v3.dictionary_entries d cross join lateral jsonb_array_elements(
     case when jsonb_typeof(d.definitions)='array' then d.definitions else '[]'::jsonb end) s
   where d.id::text=enrichment#>>'{dictionary_sense,dictionary_entry_id}'
    and d.language_code=concept->>'language_code'
    and d.provider=enrichment#>>'{dictionary_sense,provider}'
    and s->>'sense_id'=enrichment->>'sense_id'
    and s->>'sense_id'=enrichment#>>'{dictionary_sense,sense_id}'
    and s->>'text'=enrichment#>>'{dictionary_sense,text}'
  ) then 'broken_dictionary_reference'
  else 'dictionary_reference_verified' end as category
 from inventory i
)
select jsonb_build_object(
 'schema_version','m1-content-snapshot-v1','observed_at',now(),
 'environment','development','project_id','sqlcckgdfxyrepqawahn','support_language','vi',
 'inventory',(select coalesce(jsonb_agg(to_jsonb(classified) order by learning_object_id),'[]') from classified),
 'occurrences',(select coalesce(jsonb_agg(jsonb_build_object(
   'learning_object_id',learning_object_id,'transcript_segment_id',transcript_segment_id,
   'video_id',video_id,'sentence',sentence,'target_form',target_form,'concept',concept,
   'meaning',enrichment->>'contextual_meaning','part_of_speech',enrichment#>>'{dictionary_sense,pos}',
   'dictionary_sense',enrichment->'dictionary_sense',
   'enrichment_version',enrichment->>'prompt_version'
 ) order by learning_object_id),'[]') from classified where category='dictionary_reference_verified'),
 'pool',(select coalesce(jsonb_agg(jsonb_build_object(
   'language_code',language_code,'headword',headword,'meaning',meaning,'part_of_speech',part_of_speech,
   'dictionary_entry_id',dictionary_entry_id,'sense_id',sense_id,'prompt_version',prompt_version
 ) order by language_code,headword,sense_id),'[]')
 from v3.dictionary_sense_translations where support_language_code='vi')
) as snapshot;
