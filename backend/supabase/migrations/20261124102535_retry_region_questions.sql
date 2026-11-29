alter table v3.video_region_preparations
  add column questions_retry_at timestamptz,
  add column questions_retry_token uuid,
  add column questions_retry_attempts integer not null default 0 check (questions_retry_attempts between 0 and 2),
  add constraint region_question_retry_lease_check
    check (questions_retry_token is null or questions_retry_at is not null);

create index region_questions_retry_due_idx on v3.video_region_preparations (questions_retry_at, id)
  where questions_retry_at is not null and status in ('ready', 'no_content');

create function v3.replace_region_questions(p_region_id uuid, p_status text, p_questions jsonb)
returns integer language plpgsql security invoker set search_path = '' as $$
declare question jsonb; position_number integer := 0; segment uuid;
begin
  if p_status is null or p_status not in ('ready', 'none', 'failed')
     or jsonb_typeof(p_questions) is distinct from 'array' then
    raise exception 'Invalid region questions' using errcode = '23514';
  end if;
  if jsonb_array_length(p_questions) > 3
     or (p_status = 'ready') <> (jsonb_array_length(p_questions) > 0) then
    raise exception 'Invalid region questions' using errcode = '23514';
  end if;

  delete from v3.region_questions where region_preparation_id = p_region_id;
  for question in select value from jsonb_array_elements(p_questions) loop
    position_number := position_number + 1;
    segment := (question->>'evidence_segment_id')::uuid;
    if not v3.preparation_claim_covers_segment('region_preparation', p_region_id, segment)
       or coalesce(position(question->>'evidence_quote' in (
         select text from v3.transcript_segments where id = segment
       )), 0) = 0 then
      raise exception 'Question evidence outside claimed region' using errcode = '23514';
    end if;
    insert into v3.region_questions (region_preparation_id, position, question, options, correct_index,
      evidence_segment_id, evidence_quote, explanation, generation_version)
    values (p_region_id, position_number, question->>'question', question->'options',
      (question->>'correct_index')::integer, segment, question->>'evidence_quote',
      question->>'explanation', question->>'generation_version');
  end loop;
  return position_number;
end $$;

create or replace function v3.write_claimed_region_questions(
  p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint, p_status text, p_questions jsonb
) returns integer language plpgsql security invoker set search_path = '' as $$
declare intent v3.video_work_intents%rowtype; written integer;
begin
  intent := v3.lock_current_content_claim(p_intent_id, p_claim_token, p_claim_epoch, 'region_preparation');
  written := v3.replace_region_questions(intent.region_preparation_id, p_status, p_questions);
  update v3.video_region_preparations
     set questions_status = p_status, questions_retry_at = null,
         questions_retry_token = null, questions_retry_attempts = 0, updated_at = clock_timestamp()
   where id = intent.region_preparation_id;
  return written;
end $$;

create function v3.defer_claimed_region_questions(p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint)
returns integer language plpgsql security invoker set search_path = '' as $$
declare intent v3.video_work_intents%rowtype;
begin
  intent := v3.lock_current_content_claim(p_intent_id, p_claim_token, p_claim_epoch, 'region_preparation');
  perform v3.replace_region_questions(intent.region_preparation_id, 'failed', '[]');
  update v3.video_region_preparations
     set questions_status = 'failed', questions_retry_at = clock_timestamp() + interval '30 seconds',
         questions_retry_token = null, questions_retry_attempts = 0, updated_at = clock_timestamp()
   where id = intent.region_preparation_id;
  return 0;
end $$;

create function v3.claim_region_questions_retry()
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare region v3.video_region_preparations%rowtype;
begin
  update v3.video_region_preparations
     set questions_retry_at = null, questions_retry_token = null
   where id in (
     select id from v3.video_region_preparations
      where status in ('ready', 'no_content') and questions_retry_at <= clock_timestamp()
        and questions_retry_attempts = 2
      order by questions_retry_at, id for update skip locked limit 50
   );
  select * into region from v3.video_region_preparations
   where status in ('ready', 'no_content') and questions_status = 'failed'
     and questions_retry_at <= clock_timestamp() and questions_retry_attempts < 2
   order by questions_retry_at, id for update skip locked limit 1;
  if not found then return null; end if;
  update v3.video_region_preparations
     set questions_retry_attempts = questions_retry_attempts + 1,
         questions_retry_token = extensions.gen_random_uuid(),
         questions_retry_at = clock_timestamp() + interval '120 seconds'
   where id = region.id returning * into region;
  return to_jsonb(region);
end $$;

create function v3.finish_region_questions_retry(
  p_region_id uuid, p_token uuid, p_status text, p_questions jsonb, p_retryable boolean
) returns boolean language plpgsql security invoker set search_path = '' as $$
declare region v3.video_region_preparations%rowtype;
begin
  select * into region from v3.video_region_preparations
   where id = p_region_id and status in ('ready', 'no_content') and questions_status = 'failed'
     and questions_retry_token = p_token
   for update;
  if not found or region.questions_retry_at <= clock_timestamp() then return false; end if;
  perform v3.replace_region_questions(region.id, p_status, p_questions);
  update v3.video_region_preparations
     set questions_status = p_status, questions_retry_token = null, updated_at = clock_timestamp(),
         questions_retry_at = case when p_status = 'failed' and p_retryable and questions_retry_attempts < 2
                                   then clock_timestamp() + interval '2 minutes' end
   where id = region.id;
  return true;
end $$;

revoke all on function v3.replace_region_questions(uuid, text, jsonb),
  v3.defer_claimed_region_questions(uuid, uuid, bigint), v3.claim_region_questions_retry(),
  v3.finish_region_questions_retry(uuid, uuid, text, jsonb, boolean) from public, anon, authenticated;
grant execute on function v3.replace_region_questions(uuid, text, jsonb),
  v3.defer_claimed_region_questions(uuid, uuid, bigint), v3.claim_region_questions_retry(),
  v3.finish_region_questions_retry(uuid, uuid, text, jsonb, boolean) to service_role;
