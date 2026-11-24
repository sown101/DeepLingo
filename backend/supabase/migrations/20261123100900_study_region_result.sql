-- Query a learner's region result in one snapshot, without paging the learning log.
create index learner_activity_log_source_idx
  on v3.learner_activity_log(user_id, source_type, source_id, occurred_at desc, id desc)
  where source_id is not null;

create function v3.study_region_result(p_user_id uuid, p_library_item_id uuid, p_start_id uuid, p_end_id uuid)
returns jsonb language plpgsql stable security invoker set search_path = '' as $$
declare video uuid; region text := p_start_id::text || '_' || p_end_id::text;
begin
  select lv.video_id into video from v3.learner_videos lv where lv.id = p_library_item_id and lv.user_id = p_user_id;
  if not found then return jsonb_build_object('status', 'library_item_not_found'); end if;

  if not exists (
    select 1 from v3.transcript_segments first
    join v3.transcript_segments last on last.transcript_id = first.transcript_id
    join v3.video_transcripts t on t.id = first.transcript_id
    join v3.videos v on v.id = t.video_id
    where v.id = video and t.is_original and t.language_code = v.original_language_code
      and first.id = p_start_id and last.id = p_end_id
      and last.sequence_number - first.sequence_number between 0 and 39
      and last.end_ms - first.start_ms between 1 and 300000
  ) then
    return jsonb_build_object('status', 'region_not_found');
  end if;

  return (
    with rows as (
      select l.* from v3.learner_activity_log l
      where l.user_id = p_user_id and l.source_type = 'video_region' and l.source_id = region
        and l.kind in ('dictation', 'shadowing', 'region_question', 'lookup', 'word_saved')
    ), questions as (
      select distinct on (question_id) outcome
      from (select coalesce(nullif(detail->>'question_id', ''), item_id, id::text) as question_id,
                   outcome, occurred_at, id from rows where kind = 'region_question') attempts
      order by question_id, occurred_at desc, id desc
    )
    select jsonb_build_object(
      'region_id', region,
      'dictation_attempts', count(*) filter (where kind = 'dictation'),
      'dictation_sentences', count(distinct item_id) filter (where kind = 'dictation'),
      'dictation_accuracy', round(avg(score) filter (where kind = 'dictation'), 1),
      'shadowing_attempts', count(*) filter (where kind = 'shadowing'),
      'shadowing_sentences', count(distinct item_id) filter (where kind = 'shadowing'),
      'shadowing_average', round(avg(score) filter (where kind = 'shadowing'), 1),
      'questions_answered', (select count(*) from questions),
      'questions_correct', (select count(*) from questions where outcome = 'correct'),
      'lookups', count(*) filter (where kind = 'lookup'),
      'words_saved', count(*) filter (where kind = 'word_saved'),
      'practised', coalesce(bool_or(kind in ('dictation', 'shadowing', 'region_question')), false))
    from rows
  );
end
$$;

revoke all on function v3.study_region_result(uuid, uuid, uuid, uuid) from public, anon, authenticated;
grant execute on function v3.study_region_result(uuid, uuid, uuid, uuid) to service_role;
