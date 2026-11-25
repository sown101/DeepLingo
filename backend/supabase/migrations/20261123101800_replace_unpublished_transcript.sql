-- Retry an unpublished track using a complete snapshot. Never reuse an affected segment ID for different text.
create function v3.replace_claimed_transcript_segments(
  p_intent_id uuid, p_claim_token uuid, p_claim_epoch bigint, p_segments jsonb
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare i v3.video_work_intents%rowtype;
        track_id uuid;
        affected uuid[];
begin
  i := v3.lock_current_content_claim(p_intent_id, p_claim_token, p_claim_epoch, 'transcript');
  if jsonb_typeof(p_segments) is distinct from 'array' or jsonb_array_length(p_segments) = 0 then
    raise exception 'Expected a complete transcript' using errcode = '22023';
  end if;
  track_id := (p_segments->0->>'transcript_id')::uuid;
  perform 1 from v3.video_transcripts
    where id = track_id and video_id = i.video_id and is_original
      and source_generation = i.generation and not is_current for update;
  if not found or exists (
    select 1 from jsonb_populate_recordset(null::v3.transcript_segments, p_segments) n
    where n.transcript_id is distinct from track_id or n.sequence_number is null
       or n.sequence_number not between 1 and jsonb_array_length(p_segments)
  ) or (select count(distinct n.sequence_number)
        from jsonb_populate_recordset(null::v3.transcript_segments, p_segments) n) <> jsonb_array_length(p_segments) then
    raise exception 'Invalid complete transcript range' using errcode = '23514';
  end if;

  select array_agg(s.id) into affected from v3.transcript_segments s
    left join jsonb_populate_recordset(null::v3.transcript_segments, p_segments) n
      on n.sequence_number = s.sequence_number
    where s.transcript_id = track_id
      and (n.sequence_number is null or (s.start_ms, s.end_ms, s.text) is distinct from (n.start_ms, n.end_ms, n.text));
  if affected is not null then
    if exists (select 1 from v3.learning_objects where transcript_segment_id = any(affected))
       or exists (select 1 from v3.video_region_preparations where transcript_id = track_id)
       or exists (select 1 from v3.learner_video_workspaces where region_transcript_id = track_id)
       or exists (select 1 from v3.transcript_parts where transcript_id = track_id)
       or exists (select 1 from v3.learner_activity_log l join unnest(affected) a(id) on l.item_id = a.id::text
                  where l.item_type = 'segment') then
      raise exception 'Published transcript needs a new source version' using errcode = '23514';
    end if;
    delete from v3.transcript_segments where id = any(affected);
  end if;

  return v3.write_claimed_transcript_segments(p_intent_id, p_claim_token, p_claim_epoch, p_segments);
end
$$;

revoke all on function v3.replace_claimed_transcript_segments(uuid, uuid, bigint, jsonb) from public, anon, authenticated;
grant execute on function v3.replace_claimed_transcript_segments(uuid, uuid, bigint, jsonb) to service_role;
