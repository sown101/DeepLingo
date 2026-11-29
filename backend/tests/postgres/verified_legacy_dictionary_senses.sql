begin;
do $$
declare
  learner uuid := gen_random_uuid();
  video uuid := gen_random_uuid();
  track uuid := gen_random_uuid();
  first_segment uuid := gen_random_uuid();
  second_segment uuid := gen_random_uuid();
  dictionary uuid := gen_random_uuid();
  agreed uuid := gen_random_uuid();
  mixed uuid := gen_random_uuid();
  incomplete uuid := gen_random_uuid();
  linked integer;
begin
  insert into auth.users(id) values (learner);
  insert into v3.profiles(id) values (learner) on conflict (id) do nothing;
  insert into v3.videos(id, external_video_id, original_language_code, title, processing_status)
  values (video, 'audit000024', 'en', 'Legacy sense fixture', 'transcript_ready');
  insert into v3.video_transcripts(id, video_id, language_code, is_original) values (track, video, 'en', true);
  insert into v3.transcript_segments(id, transcript_id, sequence_number, start_ms, end_ms, text)
  values (first_segment, track, 1, 0, 1000, 'bank'), (second_segment, track, 2, 1000, 2000, 'bank');
  insert into v3.dictionary_entries(id, language_code, headword, normalized_headword, definitions)
  values (dictionary, 'en', 'bank', 'bank', '[{"sense_id":"fixture:first","text":"Wholly first."},
                                             {"sense_id":"fixture:second","text":"Wholly second."}]');
  insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
  values (agreed, 'en', 'vocabulary', 'bank', 'bank', 'legacy-agreed'),
         (mixed, 'en', 'vocabulary', 'bank', 'bank', 'legacy-mixed'),
         (incomplete, 'en', 'vocabulary', 'bank', 'bank', 'legacy-incomplete');
  insert into v3.concept_dictionary_links(concept_id, dictionary_entry_id)
  values (agreed, dictionary), (mixed, dictionary), (incomplete, dictionary);
  insert into v3.learning_objects(concept_id, video_id, transcript_segment_id, evidence_text,
                                  start_ms, end_ms, start_codepoint, end_codepoint, raw_ai_diagnostics)
  select sample.concept, video, sample.segment, 'bank', segment.start_ms, segment.end_ms, 0, 4,
    case when sample.sense is not null then jsonb_build_object('enrichments', jsonb_build_object('vi',
      jsonb_build_object('concept_id', sample.concept, 'concept_sense_key', c.sense_key,
        'source_language_code', 'en', 'target_language_code', 'vi', 'meaning_provenance', 'translated_from_sense',
        'dictionary_sense', jsonb_build_object('dictionary_entry_id', dictionary, 'sense_id', sample.sense))
    )) end
  from (values (agreed, first_segment, 'fixture:first'), (agreed, second_segment, 'fixture:first'),
               (mixed, first_segment, 'fixture:first'), (mixed, second_segment, 'fixture:second'),
               (incomplete, first_segment, 'fixture:first'), (incomplete, second_segment, null)
  ) as sample(concept, segment, sense)
  join v3.concepts c on c.id = sample.concept
  join v3.transcript_segments segment on segment.id = sample.segment;
  perform v3.save_learner_concept(learner, agreed, 'manual', null, 'en', null, 100, true);
  insert into v3.review_states(user_id, concept_id, language_code, review_mode, fsrs_state, version)
  values (learner, agreed, 'en', 'concept_to_meaning', 'review', 8);

  linked := v3.link_verified_legacy_dictionary_senses();
  if linked <> 1 or not exists (
      select 1 from v3.concepts where id = agreed and sense_key = 'legacy-agreed'
        and metadata->>'dictionary_entry_id' = dictionary::text
        and metadata->>'dictionary_sense_id' = 'fixture:first'
  ) then
    raise exception 'The unanimous legacy sense was not linked safely';
  end if;
  if exists (select 1 from v3.concepts where id in (mixed, incomplete) and metadata ? 'dictionary_sense_id')
     or not exists (select 1 from v3.review_states where user_id = learner and concept_id = agreed and version = 8)
     or not exists (select 1 from v3.saved_concepts where user_id = learner and concept_id = agreed)
     or v3.link_verified_legacy_dictionary_senses() <> 0 then
    raise exception 'Legacy links must be repeatable and preserve ambiguous concepts and learner history';
  end if;
end $$;
rollback;
