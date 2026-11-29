-- Apply the original track and region bounds consistently at admission.
create or replace function v3.admit_region_preparation(
  p_user_id uuid, p_library_item_id uuid, p_transcript_id uuid,
  p_start_segment_id uuid, p_end_segment_id uuid,
  p_support_language_code text, p_preparation_version text,
  p_max_segments integer, p_limit integer, p_window_seconds integer
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare lv v3.learner_videos%rowtype; v v3.videos%rowtype; t v3.video_transcripts%rowtype;
        s1 v3.transcript_segments%rowtype; s2 v3.transcript_segments%rowtype;
        r v3.video_region_preparations%rowtype; used integer; oldest timestamptz;
        intent uuid; gen integer;
begin
  if p_max_segments is null or p_max_segments < 1 or p_max_segments > 100
     or p_limit is null or p_limit < 1 or p_limit > 1000
     or p_window_seconds is null or p_window_seconds < 60 or p_window_seconds > 2678400
     or p_support_language_code is null or btrim(p_support_language_code) = ''
     or p_preparation_version is null or btrim(p_preparation_version) = '' then
    raise exception 'Invalid region preparation policy' using errcode = '22023';
  end if;
  select * into lv from v3.learner_videos where id = p_library_item_id and user_id = p_user_id;
  if not found then return jsonb_build_object('status', 'not_found'); end if;
  -- Same order as admit_video_content_work: the admission lock, then the Video.
  perform pg_advisory_xact_lock(6202050::bigint);
  select * into v from v3.videos where id = lv.video_id for update;
  select * into t from v3.video_transcripts
    where id = p_transcript_id and video_id = v.id and is_original and is_current
      and language_code = v.original_language_code
      and id = (select id from v3.video_transcripts usable
                 where usable.video_id = v.id and usable.is_original and usable.is_current
                   and usable.language_code = v.original_language_code
                 order by (usable.source = 'caption_track') desc, usable.id limit 1);
  if not found then return jsonb_build_object('status', 'region_unavailable'); end if;
  select * into s1 from v3.transcript_segments where id = p_start_segment_id and transcript_id = t.id;
  select * into s2 from v3.transcript_segments where id = p_end_segment_id and transcript_id = t.id;
  if s1.id is null or s2.id is null or s2.sequence_number < s1.sequence_number
     or s2.sequence_number - s1.sequence_number + 1 > least(p_max_segments, 40)
     or s2.end_ms - s1.start_ms not between 1 and 300000
     or (select count(*) from v3.transcript_segments
          where transcript_id = t.id and sequence_number between s1.sequence_number and s2.sequence_number)
        <> s2.sequence_number - s1.sequence_number + 1 then
    return jsonb_build_object('status', 'region_unavailable');
  end if;
  if v.processing_status not in ('transcript_ready', 'learning_objects_ready') then
    return jsonb_build_object('status', 'transcript_unavailable');
  end if;

  perform pg_advisory_xact_lock(hashtextextended('region_preparation:' || p_user_id::text, 0));
  select * into r from v3.video_region_preparations
    where transcript_id = t.id and start_segment_id = s1.id and end_segment_id = s2.id
      and support_language_code = p_support_language_code and preparation_version = p_preparation_version
    for update;

  if found and not (r.status = 'failed' and r.retryable) then
    return jsonb_build_object('status', r.status, 'region_preparation_id', r.id, 'intent_id', null,
                              'dispatch_now', false, 'usable_count', r.usable_count, 'retryable', r.retryable);
  end if;
  -- Safety cap shared with Video admission: one reconciler batch, not a measured capacity.
  if (select count(*) from v3.video_work_intents where state in ('pending', 'dispatched', 'running')) >= 50 then
    return jsonb_build_object('status', 'busy', 'region_preparation_id', r.id, 'retryable', true);
  end if;

  if found then
    select coalesce(max(generation), 0) + 1 into gen from v3.video_work_intents
      where region_preparation_id = r.id and stage = 'region_preparation';
    update v3.video_region_preparations set status = 'pending', failure_code = null, retryable = false,
      completed_at = null, updated_at = now() where id = r.id returning * into r;
    insert into v3.video_work_intents (video_id, stage, generation, region_preparation_id)
      values (v.id, 'region_preparation', gen, r.id) returning id into intent;
    return jsonb_build_object('status', r.status, 'region_preparation_id', r.id, 'intent_id', intent,
                              'dispatch_now', true, 'usable_count', r.usable_count, 'retryable', false);
  end if;

  select count(*), min(requested_at) into used, oldest from v3.learner_region_preparation_requests
    where user_id = p_user_id and requested_at > now() - make_interval(secs => p_window_seconds);
  if used >= p_limit then
    return jsonb_build_object('status', 'budget_exhausted',
                              'reset_at', oldest + make_interval(secs => p_window_seconds));
  end if;
  insert into v3.video_region_preparations (video_id, transcript_id, start_segment_id, end_segment_id,
      start_sequence, end_sequence, support_language_code, preparation_version)
    values (v.id, t.id, s1.id, s2.id, s1.sequence_number, s2.sequence_number,
            p_support_language_code, p_preparation_version)
    returning * into r;
  insert into v3.learner_region_preparation_requests (user_id, region_preparation_id) values (p_user_id, r.id);
  insert into v3.video_work_intents (video_id, stage, generation, region_preparation_id)
    values (v.id, 'region_preparation', 1, r.id) returning id into intent;
  return jsonb_build_object('status', r.status, 'region_preparation_id', r.id, 'intent_id', intent,
                            'dispatch_now', true, 'usable_count', 0, 'retryable', false);
end $$;

-- Both sides of a dictionary link must use the language of the claimed video.
create or replace function v3.link_claimed_concept_reference(
  p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint,
  p_concept_id uuid, p_dictionary_entry_id uuid, p_relation_type text
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare i v3.video_work_intents%rowtype; link v3.concept_dictionary_links%rowtype;
begin
  i := v3.lock_current_preparation_claim(p_intent_id, p_claim_token, p_claim_epoch);
  if not exists (select 1 from v3.concepts c join v3.videos v on v.original_language_code = c.language_code
                 join v3.dictionary_entries d on d.language_code = c.language_code
                 where c.id = p_concept_id and v.id = i.video_id and d.id = p_dictionary_entry_id) then
    raise exception 'Reference language outside claim' using errcode = '23514';
  end if;
  insert into v3.concept_dictionary_links (concept_id, dictionary_entry_id, relation_type)
    values (p_concept_id, p_dictionary_entry_id, p_relation_type)
    on conflict (concept_id, dictionary_entry_id) do nothing;
  select * into link from v3.concept_dictionary_links
    where concept_id = p_concept_id and dictionary_entry_id = p_dictionary_entry_id;
  return to_jsonb(link);
end $$;
