-- Serialize consent checks with the same consent row updated by revocation.
create function v3.keep_consented_speech_transcripts(p_user_id uuid, p_turns jsonb)
returns integer language plpgsql security invoker set search_path = '' as $$
declare stored_count integer;
begin
  if jsonb_typeof(p_turns) is distinct from 'array' or jsonb_array_length(p_turns) > 200 then
    raise exception 'invalid_transcript_batch' using errcode = '22023';
  end if;
  perform 1 from v3.learner_agent_consent
    where user_id = p_user_id and voice_consent and transcript_consent for share;
  if not found then return 0; end if;
  insert into v3.learner_speech_transcripts(
    user_id, session_id, turn_index, language_code, library_item_id, topic, assistance_level, agent_text,
    learner_text, recognized_text, word_scores, grammar_errors, occurred_at)
  select p_user_id, t.session_id, t.turn_index, t.language_code, t.library_item_id, t.topic, t.assistance_level,
         t.agent_text, t.learner_text, t.recognized_text, t.word_scores, t.grammar_errors, t.occurred_at
    from jsonb_populate_recordset(null::v3.learner_speech_transcripts, p_turns) as t
  on conflict (user_id, session_id, turn_index) do update set
    language_code = excluded.language_code, library_item_id = excluded.library_item_id, topic = excluded.topic,
    assistance_level = excluded.assistance_level, agent_text = excluded.agent_text,
    learner_text = excluded.learner_text, recognized_text = excluded.recognized_text, word_scores = excluded.word_scores,
    grammar_errors = excluded.grammar_errors, occurred_at = excluded.occurred_at;
  get diagnostics stored_count = row_count;
  return stored_count;
end
$$;

create function v3.record_consented_personalization_signal(
  p_user_id uuid, p_language_code text, p_kind text, p_code text, p_replace_kind boolean
) returns boolean language plpgsql security invoker set search_path = '' as $$
begin
  perform 1 from v3.learner_agent_consent where user_id = p_user_id and voice_consent for share;
  if not found then return false; end if;
  perform v3.record_personalization_signal(p_user_id, p_language_code, p_kind, p_code, p_replace_kind);
  return true;
end
$$;

revoke all on function v3.keep_consented_speech_transcripts(uuid, jsonb) from public, anon, authenticated;
revoke all on function v3.record_consented_personalization_signal(uuid, text, text, text, boolean)
  from public, anon, authenticated;
grant execute on function v3.keep_consented_speech_transcripts(uuid, jsonb) to service_role;
grant execute on function v3.record_consented_personalization_signal(uuid, text, text, text, boolean) to service_role;

create index learner_speech_transcripts_user_page_idx
  on v3.learner_speech_transcripts(user_id, occurred_at desc, id desc);
drop index v3.learner_speech_transcripts_user_idx;
