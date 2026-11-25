begin;
do $$
declare
  learner uuid := gen_random_uuid();
  other uuid := gen_random_uuid();
  outsiders uuid := gen_random_uuid();
  video uuid := gen_random_uuid();
  track uuid := gen_random_uuid();
  item uuid;
  other_item uuid;
  job jsonb;
  admitted jsonb;
  intent uuid;
  region uuid;
  batches integer := 0;
  version text := 'fixture/audit';
begin
  insert into auth.users(id) values (learner), (other), (outsiders);
  insert into v3.profiles(id) values (learner), (other), (outsiders) on conflict (id) do nothing;
  insert into v3.user_language_preferences(user_id, language_code, support_language_code)
    values (learner, 'en', 'vi'), (other, 'en', 'vi');
  insert into v3.videos(id, external_video_id, original_language_code, title, processing_status, learning_status,
                         learning_prepared_language_code, learning_object_count)
    values (video, 'audit000024', 'en', 'Whole video fixture', 'learning_objects_ready', 'ready', 'zh', 4);
  insert into v3.video_transcripts(id, video_id, language_code, is_original)
    values (track, video, 'en', true);
  insert into v3.transcript_segments(transcript_id, sequence_number, start_ms, end_ms, text)
    select track, n, (n-1)*1000, n*1000, 'Fixture caption ' || n from generate_series(1, 5) n;
  insert into v3.learner_videos(user_id, video_id) values (learner, video) returning id into item;
  insert into v3.learner_videos(user_id, video_id) values (other, video) returning id into other_item;

  if v3.admit_video_language_preparation(outsiders, item, version, 2, 1, 3600)->>'status'
       is distinct from 'not_found' then
    raise exception 'Only a learner with this Library item can enqueue';
  end if;
  admitted := v3.admit_video_language_preparation(learner, item, version, 2, 1, 3600);
  if admitted->>'status' is distinct from 'processing' or admitted->>'intent_id' is null then
    raise exception 'Opening a whole video in a different language must enqueue it';
  end if;
  admitted := v3.admit_video_language_preparation(other, other_item, version, 2, 1, 3600);
  if admitted->>'status' is distinct from 'processing' or admitted->>'intent_id' is not null
     or exists (select 1 from v3.learner_region_preparation_requests where user_id = other) then
    raise exception 'The second learner must share work without spending their allowance';
  end if;

  loop
    select active_region_id into region from v3.video_language_preparations where transcript_id = track;
    exit when region is null;
    batches := batches + 1;
    if batches > 3 then raise exception 'Whole video work failed to advance'; end if;
    select id into intent from v3.video_work_intents where region_preparation_id = region and state = 'pending';
    job := v3.claim_leased_content_work(intent, version, 2100);
    if job->>'claim_token' is null then raise exception 'The normal worker could not claim the batch'; end if;
    if batches = 2 then
      perform v3.record_content_work_failure(intent, (job->>'claim_token')::uuid,
        (job->>'claim_epoch')::bigint, 'unknown', 'unknown_failure', true);
      admitted := v3.admit_video_language_preparation(other, other_item, version, 2, 1, 3600);
      if admitted->>'status' is distinct from 'failed' then
        raise exception 'A failed batch must expose terminal status';
      end if;
      admitted := v3.admit_video_language_preparation(other, other_item, version, 2, 1, 3600, null, true);
      if admitted->>'status' is distinct from 'processing' or admitted->>'intent_id' is null then
        raise exception 'An explicit retry must keep the active range and queue it again';
      end if;
      intent := (admitted->>'intent_id')::uuid;
      job := v3.claim_leased_content_work(intent, version, 2100);
    end if;
    perform v3.complete_claimed_region_preparation(intent, (job->>'claim_token')::uuid,
      (job->>'claim_epoch')::bigint, 'ready', 1, null);
  end loop;
  if batches <> 3
     or (select max(end_sequence) from v3.video_region_preparations where transcript_id = track) <> 5
     or (select count(*) from v3.learner_region_preparation_requests where user_id = learner) <> 1
     or (select status from v3.read_video_language_preparations(other, array[video], version)) <> 'ready'
     or (select usable_count from v3.read_video_language_preparations(other, array[video], version)) <> 3
     or (select learning_prepared_language_code from v3.videos where id = video) <> 'zh' then
    raise exception 'All captions must advance and readiness must be shared without replacing the original language';
  end if;
end $$;
rollback;
