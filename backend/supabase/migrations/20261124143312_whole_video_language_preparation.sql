-- A whole-video request uses one durable region work slot at a time, with bounded batches.
create table v3.video_language_preparations (
  transcript_id uuid not null references v3.video_transcripts(id) on delete cascade,
  support_language_code text not null references v3.languages(code),
  preparation_version text not null,
  status text not null default 'processing' check (status in ('processing','ready','no_content','failed')),
  batch_size integer not null check (batch_size between 1 and 40),
  active_region_id uuid unique references v3.video_region_preparations(id) on delete set null,
  usable_count integer not null default 0,
  primary key (transcript_id, support_language_code, preparation_version)
);
alter table v3.video_language_preparations enable row level security;
revoke all on v3.video_language_preparations from public, anon, authenticated;
grant select, insert, update on v3.video_language_preparations to service_role;

create function v3.enqueue_video_language_batch(p_transcript uuid, p_support text, p_version text,
  p_after integer, p_limit integer)
returns table(region_id uuid, intent_id uuid) language plpgsql security invoker set search_path = '' as $$
declare
  first_segment v3.transcript_segments%rowtype;
  last_segment v3.transcript_segments%rowtype;
  video uuid;
begin
  select video_id into video from v3.video_transcripts where id = p_transcript and is_current;
  if video is null then return; end if;
  select * into first_segment from v3.transcript_segments
    where transcript_id = p_transcript and sequence_number > p_after order by sequence_number limit 1;
  if first_segment.id is null then return; end if;
  select * into last_segment from v3.transcript_segments
    where transcript_id = p_transcript and sequence_number between first_segment.sequence_number
      and first_segment.sequence_number + p_limit - 1 order by sequence_number desc limit 1;

  insert into v3.video_region_preparations(video_id, transcript_id, start_segment_id, end_segment_id,
    start_sequence, end_sequence, support_language_code, preparation_version)
  values (video, p_transcript, first_segment.id, last_segment.id, first_segment.sequence_number,
    last_segment.sequence_number, p_support, 'whole/' || p_version)
  returning id into region_id;
  insert into v3.video_work_intents(video_id, stage, generation, region_preparation_id)
  values (video, 'region_preparation', 1, region_id) returning id into intent_id;
  return next;
end $$;

create function v3.advance_video_language_preparation() returns trigger
language plpgsql security invoker set search_path = '' as $$
declare
  prep v3.video_language_preparations%rowtype;
  next_region uuid;
  total integer;
begin
  select * into prep from v3.video_language_preparations where active_region_id = new.id for update;
  if not found then return null; end if;
  if new.status = 'failed' or not exists (
      select 1 from v3.video_transcripts where id = prep.transcript_id and is_current
  ) then
    update v3.video_language_preparations set status = 'failed'
      where active_region_id = new.id;
    return null;
  end if;
  total := prep.usable_count + new.usable_count;
  select region_id into next_region from v3.enqueue_video_language_batch(
    prep.transcript_id, prep.support_language_code, prep.preparation_version, new.end_sequence, prep.batch_size);
  update v3.video_language_preparations
    set active_region_id = next_region, usable_count = total,
        status = case when next_region is not null then 'processing'
                      when total > 0 then 'ready' else 'no_content' end
    where active_region_id = new.id;
  return null;
end $$;
create trigger advance_video_language_batches after update of status on v3.video_region_preparations
for each row when (old.status is distinct from new.status and new.status in ('ready','no_content','failed'))
execute function v3.advance_video_language_preparation();

create function v3.admit_video_language_preparation(p_user uuid, p_library_item uuid,
  p_version text, p_batch_size integer, p_limit integer, p_window_seconds integer,
  p_base_support text default null, p_retry boolean default false)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  video v3.videos%rowtype;
  track uuid;
  support text;
  prep v3.video_language_preparations%rowtype;
  next_region uuid;
  next_intent uuid;
  generation_number integer;
begin
  -- Use the existing admissions lock order, budget, and shared active-work cap.
  perform pg_advisory_xact_lock(6202050::bigint);
  select v.* into video from v3.videos v join v3.learner_videos lv on lv.video_id = v.id
    where lv.user_id = p_user and lv.id = p_library_item for update of v;
  if not found then return jsonb_build_object('status', 'not_found'); end if;
  if video.processing_status not in ('transcript_ready','learning_objects_ready') then
    return jsonb_build_object('status', 'not_started');
  end if;
  select support_language_code into support from v3.user_language_preferences
    where user_id = p_user and language_code = video.original_language_code;
  if support is null then return jsonb_build_object('status', 'not_started'); end if;
  if video.learning_status = 'ready' and video.learning_prepared_language_code = support then
    return jsonb_build_object('status', 'ready', 'usable_count', video.learning_object_count);
  end if;
  if p_batch_size is null or p_batch_size not between 1 and 40
      or p_limit is null or p_limit not between 1 and 1000
      or p_window_seconds is null or p_window_seconds not between 60 and 2678400
      or p_version is null or btrim(p_version) = '' then
    raise exception 'Invalid whole-video preparation policy' using errcode = '22023';
  end if;
  select id into track from v3.video_transcripts where video_id = video.id and is_current and is_original
    and language_code = video.original_language_code order by (source = 'caption_track') desc, id limit 1;
  if track is null then return jsonb_build_object('status', 'not_started'); end if;

  select * into prep from v3.video_language_preparations where transcript_id = track
    and support_language_code = support and preparation_version = p_version;
  if found then
    if prep.status <> 'failed' or not p_retry then
      return jsonb_build_object('status', prep.status, 'usable_count', prep.usable_count);
    end if;
    if (select count(*) from v3.video_work_intents where state in ('pending','dispatched','running')) >= 50 then
      return jsonb_build_object('status', 'busy');
    end if;
    update v3.video_region_preparations set status = 'pending', retryable = false,
      failure_code = null, completed_at = null, updated_at = now()
      where id = prep.active_region_id and status = 'failed' and retryable;
    if not found then return jsonb_build_object('status', 'failed'); end if;
    select max(generation) + 1 into generation_number from v3.video_work_intents
      where region_preparation_id = prep.active_region_id;
    insert into v3.video_work_intents(video_id, stage, generation, region_preparation_id)
      values (video.id, 'region_preparation', generation_number, prep.active_region_id) returning id into next_intent;
    update v3.video_language_preparations set status = 'processing' where active_region_id = prep.active_region_id;
    return jsonb_build_object('status', 'processing', 'intent_id', next_intent);
  end if;
  if support = p_base_support and not p_retry and video.learning_status in ('not_started','processing')
      and exists (select 1 from v3.video_work_intents where video_id = video.id
        and stage = 'learning_preparation' and state in ('pending','dispatched','running')) then
    return jsonb_build_object('status', 'processing');
  end if;
  if (select count(*) from v3.video_work_intents where state in ('pending','dispatched','running')) >= 50 then
    return jsonb_build_object('status', 'busy');
  end if;
  perform pg_advisory_xact_lock(hashtextextended('region_preparation:' || p_user::text, 0));
  if (select count(*) from v3.learner_region_preparation_requests where user_id = p_user
      and requested_at > now() - make_interval(secs => p_window_seconds)) >= p_limit then
    return jsonb_build_object('status', 'budget_exhausted');
  end if;

  select region_id, intent_id into next_region, next_intent
    from v3.enqueue_video_language_batch(track, support, p_version, -1, p_batch_size);
  if next_region is null then return jsonb_build_object('status', 'no_content'); end if;
  insert into v3.video_language_preparations(transcript_id, support_language_code,
    preparation_version, batch_size, active_region_id)
  values (track, support, p_version, p_batch_size, next_region);
  insert into v3.learner_region_preparation_requests(user_id, region_preparation_id) values (p_user, next_region);
  return jsonb_build_object('status', 'processing', 'intent_id', next_intent);
end $$;

create function v3.read_video_language_preparations(p_user uuid, p_videos uuid[], p_version text)
returns table(video_id uuid, support_language_code text, status text, usable_count integer)
language sql stable security invoker set search_path = '' as $$
  select v.id, p.support_language_code, p.status, p.usable_count
    from v3.learner_videos lv
    join v3.videos v on v.id = lv.video_id
    join v3.user_language_preferences pref on pref.user_id = lv.user_id and pref.language_code = v.original_language_code
    join lateral (
      select t.id from v3.video_transcripts t
      where t.video_id = v.id and t.is_current and t.is_original and t.language_code = v.original_language_code
      order by (t.source = 'caption_track') desc, t.id limit 1
    ) track on true
    join v3.video_language_preparations p on p.transcript_id = track.id
      and p.support_language_code = pref.support_language_code and p.preparation_version = p_version
    where lv.user_id = p_user and v.id = any(p_videos);
$$;

revoke all on function v3.enqueue_video_language_batch(uuid,text,text,integer,integer) from public, anon, authenticated;
revoke all on function v3.advance_video_language_preparation() from public, anon, authenticated;
revoke all on function v3.admit_video_language_preparation(uuid,uuid,text,integer,integer,integer,text,boolean) from public, anon, authenticated;
revoke all on function v3.read_video_language_preparations(uuid,uuid[],text) from public, anon, authenticated;
grant execute on function v3.enqueue_video_language_batch(uuid,text,text,integer,integer) to service_role;
grant execute on function v3.admit_video_language_preparation(uuid,uuid,text,integer,integer,integer,text,boolean) to service_role;
grant execute on function v3.read_video_language_preparations(uuid,uuid[],text) to service_role;
