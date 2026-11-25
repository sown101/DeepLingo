begin;
do $$
declare
  learner uuid := gen_random_uuid();
  video uuid := gen_random_uuid();
  old_track uuid := gen_random_uuid();
  old_segment uuid := gen_random_uuid();
  revise uuid;
  first_claim jsonb;
  job jsonb;
  track uuid;
  written jsonb;
  result jsonb;
  old_preparation uuid;
  track_input jsonb;
  replacement jsonb;
begin
  insert into auth.users(id) values (learner);
  insert into v3.profiles(id) values (learner) on conflict (id) do nothing;
  insert into v3.videos(id, external_video_id, original_language_code, title, processing_status)
    values (video, 'audit000020', 'en', 'Version fixture', 'transcript_ready');
  insert into v3.video_transcripts(id, video_id, language_code, is_original)
    values (old_track, video, 'en', true);
  insert into v3.transcript_segments(id, transcript_id, sequence_number, start_ms, end_ms, text)
    values (old_segment, old_track, 1, 0, 1000, 'Original');
  insert into v3.learner_activity_log(user_id, language_code, client_event_id, kind, item_type, item_id, outcome)
    values (learner, 'en', 'audit:old-caption', 'lookup', 'segment', old_segment::text, 'done');
  insert into v3.video_work_intents(video_id, generation, stage)
    values (video, 1, 'learning_preparation') returning id into old_preparation;

  if has_function_privilege('authenticated', 'v3.queue_transcript_revision(uuid)', 'execute') then
    raise exception 'Only the backend can queue source revisions';
  end if;
  revise := v3.queue_transcript_revision(video);
  if revise is distinct from v3.queue_transcript_revision(video) then
    raise exception 'Two revision requests should share active work';
  end if;
  first_claim := v3.claim_leased_content_work(revise, null, 2100);
  track_input := jsonb_build_object('video_id', video, 'source', 'caption_track', 'language_code', 'en', 'is_original', true);

  track := (v3.write_claimed_transcript_track(revise, (first_claim->>'claim_token')::uuid,
                                            (first_claim->>'claim_epoch')::bigint, track_input)->>'id')::uuid;
  if track = old_track or (select is_current from v3.video_transcripts where id = track)
     or (select processing_status from v3.videos where id = video) <> 'transcript_ready' then
    raise exception 'Draft writes must leave the old published track available';
  end if;
  begin
    perform v3.complete_claimed_transcript(revise, (first_claim->>'claim_token')::uuid,
                                          (first_claim->>'claim_epoch')::bigint);
    raise exception 'A draft with no segments was published';
  exception when check_violation then null;
  end;
  perform v3.record_content_work_failure(revise, (first_claim->>'claim_token')::uuid,
      (first_claim->>'claim_epoch')::bigint, 'permanent', 'content_unavailable', false);
  if (select processing_status from v3.videos where id = video) <> 'transcript_ready'
     or not exists (select 1 from v3.video_transcripts where id = old_track and is_current) then
    raise exception 'A failed replacement unpublished the existing track';
  end if;

  revise := v3.queue_transcript_revision(video);
  job := v3.claim_leased_content_work(revise, null, 2100);
  track := (v3.write_claimed_transcript_track(revise, (job->>'claim_token')::uuid,
                                            (job->>'claim_epoch')::bigint, track_input)->>'id')::uuid;
  replacement := jsonb_build_array(jsonb_build_object(
    'transcript_id', track, 'sequence_number', 1, 'start_ms', 0, 'end_ms', 1100, 'text', 'Revised'));
  written := v3.replace_claimed_transcript_segments(revise, (job->>'claim_token')::uuid,
                                                     (job->>'claim_epoch')::bigint, replacement);
  if (written->0->>'id')::uuid is not distinct from old_segment then
    raise exception 'The revision reused an existing segment ID';
  end if;
  result := v3.complete_claimed_transcript(revise, (job->>'claim_token')::uuid, (job->>'claim_epoch')::bigint);
  if (select id from v3.video_transcripts where video_id = video and is_current) is distinct from track
     or (select text from v3.transcript_segments where id = old_segment) is distinct from 'Original'
     or not exists (select 1 from v3.learner_activity_log where user_id = learner and item_id = old_segment::text)
     or (select state from v3.video_work_intents where id = old_preparation) is distinct from 'failed'
     or result->>'preparation_intent_id' is null then
    raise exception 'Publishing must switch the current source, keep history and enqueue new preparation';
  end if;
  begin
    perform v3.replace_claimed_transcript_segments(revise, (job->>'claim_token')::uuid,
                                                     (job->>'claim_epoch')::bigint, replacement);
    raise exception 'A completed worker still writes segments';
  exception when sqlstate 'DL001' then null;
  end;
end
$$;
rollback;
