-- Capture all export projections and their labels in the snapshot of one read.
create function v3.read_learner_export_snapshot(p_user_id uuid)
returns jsonb language plpgsql stable security invoker set search_path = '' as $$
declare
  snapshot_payload jsonb;
  labels jsonb;
  row_cap constant integer := 100000;
begin
  select jsonb_build_object(
    'profiles', coalesce((select jsonb_agg(rows)
      from (select id, display_name, timezone, created_at
            from v3.profiles
            where id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'user_language_preferences', coalesce((select jsonb_agg(rows)
      from (select id, user_id, language_code, support_language_code, target_level, declared_level, learning_goal,
                   is_primary, created_at, updated_at
            from v3.user_language_preferences
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'saved_concepts', coalesce((select jsonb_agg(rows)
      from (select id, user_id, concept_id, note, save_source, created_at, status, explicit, priority,
                   level_label, rung, activated_at, language_code, favorite
            from v3.saved_concepts
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'target_events', coalesce((select jsonb_agg(rows)
      from (select id, user_id, concept_id, kind, outcome, context_key, quote, error_type, occurred_at
            from v3.target_events
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'learner_video_words', coalesce((select jsonb_agg(rows)
      from (select user_id, library_item_id, concept_id, created_at
            from v3.learner_video_words
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'word_groups', coalesce((select jsonb_agg(rows)
      from (select id, user_id, language_code, name, color, description, created_at
            from v3.word_groups
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'word_group_items', coalesce((select jsonb_agg(rows)
      from (select group_id, saved_concept_id, added_at
            from v3.word_group_items
            where group_id in (select id from v3.word_groups where user_id = p_user_id)
            limit row_cap + 1) rows), '[]'::jsonb),
    'word_group_import_rows', coalesce((select jsonb_agg(rows)
      from (select id, user_id, group_id, position, raw_text, user_gloss, resolution, created_at
            from v3.word_group_import_rows
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'learner_agent_consent', coalesce((select jsonb_agg(rows)
      from (select user_id, voice_consent, decided_at, updated_at, transcript_consent, transcript_decided_at
            from v3.learner_agent_consent
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'learner_personalization_signals', coalesce((select jsonb_agg(rows)
      from (select id, user_id, language_code, kind, code, usage_count, created_at, updated_at
            from v3.learner_personalization_signals
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'learner_pronunciation_scores', coalesce((select jsonb_agg(rows)
      from (select id, user_id, occurred_at, language_code, source, pronunciation, accuracy, fluency, weak_words
            from v3.learner_pronunciation_scores
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'learner_speech_transcripts', coalesce((select jsonb_agg(rows)
      from (select id, user_id, session_id, turn_index, language_code, library_item_id, topic, assistance_level,
                   agent_text, learner_text, recognized_text, word_scores, grammar_errors, occurred_at,
                   created_at
            from v3.learner_speech_transcripts
            where user_id = p_user_id and occurred_at > now() - interval '12 months'
            limit row_cap + 1) rows), '[]'::jsonb),
    'learner_videos', coalesce((select jsonb_agg(rows)
      from (select id, user_id, video_id, created_at
            from v3.learner_videos
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'videos', coalesce((select jsonb_agg(rows)
      from (select id, source, external_video_id, title, original_language_code
            from v3.videos
            where id in (select video_id from v3.learner_videos where user_id = p_user_id)
            limit row_cap + 1) rows), '[]'::jsonb),
    'learner_video_workspaces', coalesce((select jsonb_agg(rows)
      from (select user_id, library_item_id, position_ms, region_transcript_id, region_start_segment_id,
                   region_end_segment_id
            from v3.learner_video_workspaces
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'learner_concept_images', coalesce((select jsonb_agg(rows)
      from (select user_id, concept_id, image_url, thumbnail_url, title, creator, license, source_url
            from v3.learner_concept_images
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'review_states', coalesce((select jsonb_agg(rows)
      from (select id, user_id, concept_id, review_mode, due_at, reps, lapses, last_reviewed_at, created_at
            from v3.review_states
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'review_events', coalesce((select jsonb_agg(rows)
      from (select id, review_state_id, review_mode, rating, reviewed_at
            from v3.review_events
            where review_state_id in (select id from v3.review_states where user_id = p_user_id)
            limit row_cap + 1) rows), '[]'::jsonb),
    'review_history_archive', coalesce((select jsonb_agg(rows)
      from (select user_id, entity, original_id, snapshot
            from v3.review_history_archive
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'learner_activity_log', coalesce((select jsonb_agg(rows)
      from (select id, user_id, language_code, kind, item_type, item_id, source_type, source_id, outcome, score,
                   detail, occurred_at
            from v3.learner_activity_log
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'learner_study_requests', coalesce((select jsonb_agg(rows)
      from (select id, user_id, language_code, kind, item_type, item_id, reason, status, created_by, created_at,
                   closed_at
            from v3.learner_study_requests
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'companion_plans', coalesce((select jsonb_agg(rows)
      from (select id, user_id, language_code, plan_day, intro, created_at
            from v3.companion_plans
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'companion_proposals', coalesce((select jsonb_agg(rows)
      from (select id, user_id, plan_id, position, kind, library_item_id, video_title, companion_entry,
                   item_count, minutes, reason, status, decided_at, created_at
            from v3.companion_proposals
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'speaking_sessions', coalesce((select jsonb_agg(rows)
      from (select id, user_id, language_code, library_item_id, status, targets, events, occurred_at, created_at
            from v3.speaking_sessions
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'learner_agent_memory', coalesce((select jsonb_agg(rows)
      from (select id, user_id, language_code, kind, text, created_at
            from v3.learner_agent_memory
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb),
    'learner_grammar_progress', coalesce((select jsonb_agg(rows)
      from (select user_id, language_code, grammar_key, lesson_learned_at, attempts, correct_count,
                   last_attempt_at, last_correct_at, updated_at
            from v3.learner_grammar_progress
            where user_id = p_user_id
            limit row_cap + 1) rows), '[]'::jsonb)
  ) into snapshot_payload;

  if exists (select 1 from jsonb_each(snapshot_payload) rowset where jsonb_array_length(rowset.value) > row_cap) then
    raise exception 'Learner export exceeds the row limit' using errcode = '54000';
  end if;

  select coalesce(jsonb_agg(related), '[]'::jsonb) into labels
  from (
    select id, canonical_text from v3.concepts
    where id in (
      select distinct (case when label ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
                            then label::uuid end)
      from (select value #>> '{}' as label
              from jsonb_path_query(snapshot_payload, 'lax $.**.concept_id') as field(value)) refs
    )
    limit row_cap + 1
  ) related;
  if jsonb_array_length(labels) > row_cap then
    raise exception 'Learner export exceeds the row limit' using errcode = '54000';
  end if;
  return snapshot_payload || jsonb_build_object('concepts', labels);
end $$;

revoke all on function v3.read_learner_export_snapshot(uuid) from public, anon, authenticated;
grant execute on function v3.read_learner_export_snapshot(uuid) to service_role;
