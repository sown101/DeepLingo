begin;
do $$
declare
  learner uuid := gen_random_uuid();
  other_learner uuid := gen_random_uuid();
  video uuid := gen_random_uuid();
  track uuid := gen_random_uuid();
  segment uuid := gen_random_uuid();
  travel uuid := gen_random_uuid();
  other_word uuid := gen_random_uuid();
  cursor_id uuid;
  page_count integer;
  total_count integer := 0;
begin
  insert into auth.users(id) values (learner), (other_learner);
  insert into v3.profiles(id) values (learner), (other_learner) on conflict (id) do nothing;
  insert into v3.videos(id, external_video_id, original_language_code, title, processing_status)
  values (video, 'audit000022', 'en', 'Saved forms fixture', 'transcript_ready');
  insert into v3.video_transcripts(id, video_id, language_code, is_original) values (track, video, 'en', true);
  insert into v3.transcript_segments(id, transcript_id, sequence_number, start_ms, end_ms, text)
  values (segment, track, 1, 0, 1000, 'travelling');
  insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
  values (travel, 'en', 'vocabulary', 'travel', 'travel', 'fixture-saved-travel'),
         (other_word, 'en', 'vocabulary', 'journey', 'journey', 'fixture-other-word');
  perform v3.save_learner_concept(learner, travel, 'manual', null, 'en', null, 100, true);
  perform v3.save_learner_concept(other_learner, travel, 'manual', null, 'en', null, 100, true);
  perform v3.save_learner_concept(other_learner, other_word, 'manual', null, 'en', null, 100, true);
  update v3.saved_concepts set status = 'suspended' where user_id = learner and concept_id = travel;
  insert into v3.learner_videos(user_id, video_id) values (learner, video);
  insert into v3.learning_objects(concept_id, video_id, transcript_segment_id, evidence_text,
                                  start_ms, end_ms, start_codepoint, end_codepoint)
  values (travel, video, segment, 'travelling', 0, 1000, 0, 10);
  if (select variants from v3.saved_word_matching_forms(learner, 'en')) is distinct from array['travelling']
     or (select canonical_text from v3.saved_word_matching_forms(learner, 'en')) is distinct from 'travel'
     or (select variants from v3.saved_word_matching_forms(other_learner, 'en') where concept_id = travel)
        is distinct from array[]::text[]
     or exists (select 1 from v3.saved_word_matching_forms(learner, 'zh'))
     or has_function_privilege('authenticated', 'v3.saved_word_matching_forms(uuid,text,uuid)', 'execute') then
    raise exception 'The shortlist must scope saved words, language and video variants to the learner';
  end if;

  with words as (
    insert into v3.concepts(language_code, type, canonical_text, normalized_text, sense_key)
    select 'en', 'vocabulary', 'fixture-form-' || i, 'fixture-form-' || i, 'fixture-form-' || i
    from generate_series(1, 2000) i returning id
  )
  insert into v3.saved_concepts(user_id, concept_id, language_code, status, save_source, activated_at)
  select learner, id, 'en', 'active', 'manual', now() from words;
  for page in 1..6 loop
    select count(*), (array_agg(concept_id order by concept_id desc))[1]
      into page_count, cursor_id from v3.saved_word_matching_forms(learner, 'en', cursor_id);
    if page_count = 0 then exit; end if;
    total_count := total_count + page_count;
  end loop;
  if total_count <> 2001 then
    raise exception 'The shortlist omitted saved words after the former list limit';
  end if;
end $$;
rollback;
