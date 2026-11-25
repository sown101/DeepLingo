-- Build and publish a new track while keeping the previous track and its segment IDs.
create or replace function v3.write_claimed_transcript_track(
  p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint, p_track jsonb
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare i v3.video_work_intents%rowtype; t v3.video_transcripts%rowtype;
begin
  i := v3.lock_current_content_claim(p_intent_id, p_claim_token, p_claim_epoch, 'transcript');
  t := jsonb_populate_record(null::v3.video_transcripts, p_track);
  if t.video_id is distinct from i.video_id or t.is_original is distinct from true
     or not exists (select 1 from v3.videos where id = i.video_id and original_language_code = t.language_code) then
    raise exception 'Invalid claimed transcript context' using errcode = '23514';
  end if;
  insert into v3.video_transcripts (video_id, language_code, source, is_original, source_generation,
                                    is_current, provider_metadata)
    values (i.video_id, t.language_code, t.source, true, i.generation, false,
            coalesce(t.provider_metadata, '{}'::jsonb))
    on conflict (video_id, source_generation) where is_original and source_generation > 0
    do update set source = excluded.source, provider_metadata = excluded.provider_metadata, updated_at = clock_timestamp()
    where not video_transcripts.is_current
    returning * into t;
  if not found then
    raise exception 'Published transcript is immutable' using errcode = '23514';
  end if;
  return to_jsonb(t);
end $$;

create or replace function v3.complete_claimed_transcript(p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  i v3.video_work_intents%rowtype;
  v v3.videos%rowtype;
  track v3.video_transcripts%rowtype;
  prep uuid;
  gen integer;
  ts timestamptz;
begin
  i := v3.lock_current_content_claim(p_intent_id, p_claim_token, p_claim_epoch, 'transcript');
  select * into track from v3.video_transcripts
    where video_id = i.video_id and is_original and source_generation = i.generation and not is_current;
  if track.id is null or not exists (select 1 from v3.transcript_segments where transcript_id = track.id) then
    raise exception 'Claim has no complete transcript' using errcode = '23514';
  end if;
  ts := clock_timestamp();
  update v3.video_transcripts set is_current = false, updated_at = ts
    where video_id = track.video_id and language_code = track.language_code and is_original and is_current;
  if found then
    -- Work tied to the previous version cannot mark the new track prepared.
    update v3.video_work_intents set state = 'failed', claim_token = null, lease_expires_at = null,
      completed_at = ts, failure_class = 'permanent', failure_code = 'configuration_error',
      last_error_at = ts, updated_at = ts
      where video_id = i.video_id and stage = 'learning_preparation' and state in ('pending', 'dispatched', 'running');
    update v3.videos set learning_status = 'not_started', learning_object_count = 0,
      learning_prepared_language_code = null, learning_failure_code = null, learning_retryable = false,
      learning_started_at = null, learning_completed_at = null, learning_preparation_version = null
      where id = i.video_id;
  end if;
  update v3.video_transcripts set is_current = true, updated_at = ts where id = track.id;
  update v3.videos set processing_status = 'transcript_ready', processing_error = null,
    processing_error_code = null, processing_retryable = false, processing_completed_at = ts, updated_at = ts
    where id = i.video_id returning * into v;
  update v3.video_work_intents set state = 'completed', completed_at = ts,
    claim_token = null, lease_expires_at = null, updated_at = ts where id = i.id;
  if v.learning_status = 'not_started' then
    select id into prep from v3.video_work_intents where video_id = v.id and stage = 'learning_preparation'
      and state in ('pending', 'dispatched', 'running') order by generation desc limit 1;
    if prep is null then
      select coalesce(max(generation), 0) + 1 into gen from v3.video_work_intents
        where video_id = v.id and stage = 'learning_preparation';
      insert into v3.video_work_intents (video_id, stage, generation)
        values (v.id, 'learning_preparation', gen) returning id into prep;
    end if;
  end if;
  return jsonb_build_object('video', to_jsonb(v), 'preparation_intent_id', prep);
end $$;

-- Service-only reprocessing uses the existing worker and keeps playback available.
create function v3.queue_transcript_revision(p_video_id uuid)
returns uuid language plpgsql security invoker set search_path = '' as $$
declare intent uuid; gen integer;
begin
  perform pg_advisory_xact_lock(6202050::bigint);
  perform 1 from v3.videos v where v.id = p_video_id
    and v.processing_status in ('transcript_ready', 'learning_objects_ready')
    and exists (select 1 from v3.video_transcripts t where t.video_id = v.id and t.is_current
                and t.is_original and t.language_code = v.original_language_code)
    for update;
  if not found then raise exception 'A published transcript is required' using errcode = '23514'; end if;
  select id into intent from v3.video_work_intents where video_id = p_video_id and stage = 'transcript'
    and state in ('pending', 'dispatched', 'running');
  if intent is not null then return intent; end if;
  if (select count(*) from v3.video_work_intents where state in ('pending', 'dispatched', 'running')) >= 50 then
    raise exception 'Content admission temporarily unavailable' using errcode = 'DL002';
  end if;
  select coalesce(max(generation), 0) + 1 into gen from v3.video_work_intents
    where video_id = p_video_id and stage = 'transcript';
  insert into v3.video_work_intents(video_id, stage, generation, replace_transcript)
    values (p_video_id, 'transcript', gen, true) returning id into intent;
  return intent;
end $$;

revoke all on function v3.queue_transcript_revision(uuid) from public, anon, authenticated;
grant execute on function v3.queue_transcript_revision(uuid) to service_role;

create or replace function v3.claim_leased_content_work(
  p_intent_id uuid, p_preparation_version text default null, p_lease_seconds integer default 2100
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare i v3.video_work_intents%rowtype; v v3.videos%rowtype;
        r v3.video_region_preparations%rowtype; ts timestamptz;
begin
  if p_lease_seconds is null or p_lease_seconds < 1 or p_lease_seconds > 86400 then
    raise exception 'Invalid Content lease' using errcode = '22023';
  end if;
  select * into i from v3.video_work_intents where id = p_intent_id;
  if not found then return null; end if;
  select * into v from v3.videos where id = i.video_id for update;
  if not found then return null; end if;
  select * into i from v3.video_work_intents where id = p_intent_id for update;
  if i.stage = 'region_preparation' then
    select * into r from v3.video_region_preparations where id = i.region_preparation_id for update;
    if not found then return null; end if;
  end if;
  ts := clock_timestamp();
  if i.state not in ('pending', 'dispatched')
     or (i.state = 'pending' and i.next_dispatch_at > ts)
     or (i.next_retry_at is not null and i.next_retry_at > ts) then return null; end if;
  if i.claim_epoch >= (case when i.stage = 'transcript' then 4 else 3 end) then
    if i.stage = 'transcript' then
      update v3.videos set processing_status = 'failed', processing_error = null,
        processing_error_code = 'processing_failed', processing_retryable = true,
        processing_completed_at = ts, updated_at = ts where id = i.video_id and not i.replace_transcript;
    elsif i.stage = 'learning_preparation' then
      update v3.videos set learning_status = 'failed', learning_failure_code = 'preparation_failed',
        learning_retryable = true, learning_completed_at = ts, updated_at = ts where id = i.video_id;
    else
      update v3.video_region_preparations set status = 'failed', failure_code = 'preparation_failed',
        retryable = true, completed_at = ts, updated_at = ts where id = r.id;
    end if;
    update v3.video_work_intents set state = 'failed', completed_at = ts,
      claim_token = null, lease_expires_at = null, next_retry_at = null, updated_at = ts,
      failure_code = coalesce(failure_code, 'retry_exhausted'),
      failure_class = coalesce(failure_class, 'transient'), last_error_at = ts where id = i.id;
    return null;
  end if;
  if i.stage = 'transcript' then
    if i.replace_transcript then
      if v.processing_status not in ('transcript_ready', 'learning_objects_ready') then return null; end if;
    else
      if v.processing_status not in ('pending', 'processing') then return null; end if;
      update v3.videos set processing_status = 'processing', processing_error = null,
        processing_error_code = null, processing_retryable = false,
        processing_started_at = ts, processing_completed_at = null, updated_at = ts where id = v.id;
    end if;
  elsif i.stage = 'learning_preparation' then
    if p_preparation_version is null or btrim(p_preparation_version) = ''
       or v.learning_status not in ('not_started', 'processing')
       or v.processing_status not in ('transcript_ready', 'learning_objects_ready') then return null; end if;
    update v3.videos set learning_status = 'processing', learning_preparation_version = p_preparation_version,
      learning_failure_code = null, learning_retryable = false,
      learning_started_at = ts, learning_completed_at = null, updated_at = ts where id = v.id;
  else
    if r.status not in ('pending', 'processing')
       or v.processing_status not in ('transcript_ready', 'learning_objects_ready') then return null; end if;
    if p_preparation_version is distinct from r.preparation_version
       and ('whole/' || p_preparation_version) is distinct from r.preparation_version then
      -- A worker of another version must not prepare this region; a request under the new
      -- version is a different region row. Terminal, so the intent is not redispatched forever.
      update v3.video_region_preparations set status = 'failed', failure_code = 'preparation_version_changed',
        retryable = false, completed_at = ts, updated_at = ts where id = r.id;
      update v3.video_work_intents set state = 'failed', completed_at = ts, claim_token = null,
        lease_expires_at = null, next_retry_at = null, updated_at = ts, failure_class = 'permanent',
        failure_code = 'configuration_error', last_error_at = ts where id = i.id;
      return null;
    end if;
    update v3.video_region_preparations set status = 'processing', failure_code = null, retryable = false,
      started_at = ts, completed_at = null, updated_at = ts where id = r.id;
  end if;
  update v3.video_work_intents set state = 'running', claim_token = extensions.gen_random_uuid(),
    claim_epoch = claim_epoch + 1, claimed_at = ts, next_retry_at = null,
    lease_expires_at = ts + make_interval(secs => p_lease_seconds), updated_at = ts
    where id = i.id returning * into i;
  return to_jsonb(i);
end $$;

create or replace function v3.recover_expired_content_work(p_limit integer default 50)
returns integer language plpgsql security invoker set search_path = '' as $$
declare candidate record; i v3.video_work_intents%rowtype; recovered integer := 0; ts timestamptz;
begin
  if p_limit is null or p_limit < 1 or p_limit > 100 then
    raise exception 'Recovery limit must be 1..100' using errcode = '22023';
  end if;
  for candidate in select id, video_id from v3.video_work_intents
    where state = 'running' and lease_expires_at <= clock_timestamp()
    order by lease_expires_at, id limit p_limit
  loop
    perform 1 from v3.videos where id = candidate.video_id for update skip locked;
    if not found then continue; end if;
    select * into i from v3.video_work_intents where id = candidate.id for update;
    ts := clock_timestamp();
    if i.state <> 'running' or i.lease_expires_at > ts then continue; end if;
    if i.claim_epoch >= (case when i.stage = 'transcript' then 4 else 3 end) then
      if i.stage = 'transcript' then
        update v3.videos set processing_status = 'failed', processing_error = null,
          processing_error_code = 'processing_failed', processing_retryable = true,
          processing_completed_at = ts, updated_at = ts where id = i.video_id and not i.replace_transcript;
      elsif i.stage = 'learning_preparation' then
        update v3.videos set learning_status = 'failed', learning_failure_code = 'preparation_failed',
          learning_retryable = true, learning_completed_at = ts, updated_at = ts where id = i.video_id;
      else
        update v3.video_region_preparations set status = 'failed', failure_code = 'preparation_failed',
          retryable = true, completed_at = ts, updated_at = ts where id = i.region_preparation_id;
      end if;
      update v3.video_work_intents set state = 'failed', claim_token = null,
        lease_expires_at = null, recovery_count = recovery_count + 1, completed_at = ts, next_retry_at = null,
        failure_class = 'transient', failure_code = 'lease_lost', last_error_at = ts,
        updated_at = ts where id = i.id;
    else
      update v3.video_work_intents set state = 'pending', claim_token = null,
        lease_expires_at = null, recovery_count = recovery_count + 1,
        failure_class = 'transient', failure_code = 'lease_lost', last_error_at = ts,
        next_dispatch_at = ts + make_interval(secs => (60 * power(2, i.claim_epoch - 1))::integer),
        next_retry_at = ts + make_interval(secs => (60 * power(2, i.claim_epoch - 1))::integer),
        updated_at = ts where id = i.id;
    end if;
    recovered := recovered + 1;
  end loop;
  return recovered;
end $$;
