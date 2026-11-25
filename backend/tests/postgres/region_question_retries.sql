begin;
do $$
declare
  video uuid := gen_random_uuid();
  track uuid := gen_random_uuid();
  segment uuid := gen_random_uuid();
  other_segment uuid := gen_random_uuid();
  region uuid := gen_random_uuid();
  intent uuid;
  initial jsonb;
  first_retry jsonb;
  second_retry jsonb;
  questions jsonb;
begin
  insert into v3.videos(id, external_video_id, original_language_code, title, processing_status)
  values (video, 'audit000021', 'en', 'Region retry fixture', 'transcript_ready');
  insert into v3.video_transcripts(id, video_id, language_code, is_original) values (track, video, 'en', true);
  insert into v3.transcript_segments(id, transcript_id, sequence_number, start_ms, end_ms, text)
  values (segment, track, 1, 0, 1200, 'They took a taxi.'),
         (other_segment, track, 2, 1200, 2500, 'They parked a car.');
  insert into v3.video_region_preparations(id, video_id, transcript_id, start_segment_id, end_segment_id,
                                           start_sequence, end_sequence, support_language_code, preparation_version)
  values (region, video, track, segment, segment, 1, 1, 'vi', 'fixture');
  insert into v3.video_work_intents(video_id, region_preparation_id, generation, stage)
  values (video, region, 1, 'region_preparation') returning id into intent;
  initial := v3.claim_leased_content_work(intent, 'fixture', 2100);
  perform v3.defer_claimed_region_questions(intent, (initial->>'claim_token')::uuid,
                                           (initial->>'claim_epoch')::bigint);
  update v3.video_region_preparations set questions_retry_at = clock_timestamp() - interval '1 second'
   where id = region;
  if v3.claim_region_questions_retry() is not null then
    raise exception 'Questions must wait for the original region worker to finish';
  end if;
  perform v3.complete_claimed_region_preparation(intent, (initial->>'claim_token')::uuid,
    (initial->>'claim_epoch')::bigint, 'ready', 3, null);
  first_retry := v3.claim_region_questions_retry();
  if first_retry->>'id' is distinct from region::text or v3.claim_region_questions_retry() is not null then
    raise exception 'One region retry should have only one lease';
  end if;
  update v3.video_region_preparations set questions_retry_at = clock_timestamp() - interval '1 second'
   where id = region;
  second_retry := v3.claim_region_questions_retry();
  if second_retry->>'questions_retry_attempts' is distinct from '2'
     or v3.finish_region_questions_retry(region, (first_retry->>'questions_retry_token')::uuid, 'none', '[]', false) then
    raise exception 'An expired retry must not write after replacement';
  end if;
  questions := jsonb_build_array(jsonb_build_object(
    'question', 'How did they travel?', 'options', jsonb_build_array('Taxi', 'Train', 'Bus', 'Bike'),
    'correct_index', 0, 'evidence_segment_id', other_segment, 'evidence_quote', 'a car',
    'explanation', 'The chosen option follows from the quote.', 'generation_version', 'fixture'));
  begin
    perform v3.finish_region_questions_retry(region, (second_retry->>'questions_retry_token')::uuid,
      'ready', questions, false);
    raise exception 'Evidence outside the region was accepted';
  exception when check_violation then null;
  end;
  questions := jsonb_set(jsonb_set(questions, '{0,evidence_segment_id}', to_jsonb(segment)),
                         '{0,evidence_quote}', '"a taxi"');
  if not v3.finish_region_questions_retry(region, (second_retry->>'questions_retry_token')::uuid,
      'ready', questions, false) then
    raise exception 'Current question retry failed to save';
  end if;
  if not exists (select 1 from v3.video_region_preparations where id = region and status = 'ready'
                  and usable_count = 3 and questions_status = 'ready' and questions_retry_at is null)
     or not exists (select 1 from v3.region_questions where region_preparation_id = region
                    and evidence_segment_id = segment) then
    raise exception 'Retry should publish grounded questions and preserve ready vocabulary';
  end if;
end $$;
rollback;
