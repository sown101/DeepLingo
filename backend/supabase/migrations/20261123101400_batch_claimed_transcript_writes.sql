-- Write transcript rows as sets while keeping the same fenced claim and returned row order.
create or replace function v3.write_claimed_transcript_segments(
  p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint, p_segments jsonb
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  i v3.video_work_intents%rowtype;
  result jsonb;
begin
  i := v3.lock_current_content_claim(p_intent_id, p_claim_token, p_claim_epoch, 'transcript');
  if jsonb_typeof(p_segments) is distinct from 'array' then
    raise exception 'Invalid segment batch' using errcode = '22023';
  end if;
  if exists (
    select 1 from jsonb_populate_recordset(null::v3.transcript_segments, p_segments) s
    left join v3.video_transcripts t on t.id = s.transcript_id and t.video_id = i.video_id
      and t.source_generation = i.generation and not t.is_current
    where t.id is null
  ) then
    raise exception 'Segment outside claimed Video' using errcode = '23514';
  end if;
  with written as (
      insert into v3.transcript_segments (transcript_id, sequence_number, start_ms, end_ms, text)
        select s.transcript_id, s.sequence_number, s.start_ms, s.end_ms, s.text
        from jsonb_populate_recordset(null::v3.transcript_segments, p_segments) s
      on conflict (transcript_id, sequence_number) do update set
        start_ms = excluded.start_ms, end_ms = excluded.end_ms, text = excluded.text, updated_at = clock_timestamp()
      returning *
    )
    select coalesce(jsonb_agg(to_jsonb(written) order by input.position), '[]'::jsonb) into result
    from written join jsonb_array_elements(p_segments) with ordinality as input(value, position)
      on written.transcript_id = (input.value->>'transcript_id')::uuid
      and written.sequence_number = (input.value->>'sequence_number')::int;
  return result;
end
$$;

create or replace function v3.write_claimed_segment_romanizations(
  p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint, p_romanizations jsonb
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  i v3.video_work_intents%rowtype;
  result jsonb;
begin
  i := v3.lock_current_content_claim(p_intent_id, p_claim_token, p_claim_epoch, 'transcript');
  if jsonb_typeof(p_romanizations) is distinct from 'array' then
    raise exception 'Invalid romanization batch' using errcode = '22023';
  end if;
  if exists (
    select 1 from jsonb_populate_recordset(null::v3.segment_romanizations, p_romanizations) r
    left join v3.transcript_segments s on s.id = r.transcript_segment_id
    left join v3.video_transcripts t on t.id = s.transcript_id and t.video_id = i.video_id
      and t.source_generation = i.generation and not t.is_current
    where t.id is null
  ) then
    raise exception 'Romanization outside claimed Video' using errcode = '23514';
  end if;
  with written as (
      insert into v3.segment_romanizations (transcript_segment_id, romanization_system_id, text, source)
        select r.transcript_segment_id, r.romanization_system_id, r.text, r.source
        from jsonb_populate_recordset(null::v3.segment_romanizations, p_romanizations) r
      on conflict (transcript_segment_id, romanization_system_id) do update set
        text = excluded.text, source = excluded.source, updated_at = clock_timestamp()
      returning *
    )
    select coalesce(jsonb_agg(to_jsonb(written) order by input.position), '[]'::jsonb) into result
    from written join jsonb_array_elements(p_romanizations) with ordinality as input(value, position)
      on written.transcript_segment_id = (input.value->>'transcript_segment_id')::uuid
      and written.romanization_system_id = (input.value->>'romanization_system_id')::uuid;
  return result;
end
$$;
