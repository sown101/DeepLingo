begin;
do $$
declare
  video uuid := gen_random_uuid();
  track uuid := gen_random_uuid();
  segment uuid := gen_random_uuid();
  previous uuid;
  held uuid;
  rows jsonb;
begin
  insert into v3.videos(id, external_video_id, original_language_code, title, processing_status)
    values (video, 'audit000021', 'en', 'Translation lease fixture', 'transcript_ready');
  insert into v3.video_transcripts(id, video_id, language_code, is_original)
    values (track, video, 'en', true);
  insert into v3.transcript_segments(id, transcript_id, sequence_number, start_ms, end_ms, text)
    values (segment, track, 1, 0, 1000, 'Hello');
  rows := jsonb_build_array(jsonb_build_object('transcript_segment_id', segment, 'text', 'Xin chào',
                                               'provider_metadata', '{}'::jsonb));

  previous := v3.claim_segment_translation(track, 'vi');
  if previous is null or v3.claim_segment_translation(track, 'vi') is not null
     or v3.claim_segment_translation(track, 'zh') is null then
    raise exception 'Only one worker per transcript and support language may claim translation';
  end if;
  update v3.segment_translation_leases set expires_at = clock_timestamp() - interval '1 second'
    where transcript_id = track and language_code = 'vi';
  held := v3.claim_segment_translation(track, 'vi');
  if held is null or held = previous then
    raise exception 'An expired translation lease could not be reclaimed';
  end if;
  if v3.store_claimed_segment_translations(track, 'vi', previous, rows) <> 0 then
    raise exception 'A stale worker cannot store translations';
  end if;
  if v3.store_claimed_segment_translations(track, 'vi', held, rows) <> 1 then
    raise exception 'The current worker must be able to store translations';
  end if;
  if v3.store_claimed_segment_translations(track, 'vi', held, rows) <> 0 then
    raise exception 'An existing translation must be preserved';
  end if;
  perform v3.release_segment_translation(track, 'vi', previous);
  if v3.claim_segment_translation(track, 'vi') is not null then
    raise exception 'A stale worker removed the new translation lease';
  end if;
  perform v3.release_segment_translation(track, 'vi', held);
  update v3.video_transcripts set is_current = false where id = track;
  if v3.claim_segment_translation(track, 'vi') is not null then
    raise exception 'Archived tracks cannot start new translation work';
  end if;
end
$$;
rollback;
