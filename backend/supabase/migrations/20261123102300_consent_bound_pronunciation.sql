-- Audio-derived scores and activity check the consent row at the time they commit.
alter table v3.learner_pronunciation_scores
  drop constraint learner_pronunciation_scores_source_check,
  add constraint learner_pronunciation_scores_source_check
    check (source in ('conversation', 'shadowing', 'jam', 'word'));

create function v3.record_consented_pronunciation(p_user_id uuid, p_score jsonb)
returns boolean language plpgsql security invoker set search_path = '' as $$
begin
  perform 1 from v3.learner_agent_consent where user_id = p_user_id and voice_consent for share;
  if not found then return false; end if;

  insert into v3.learner_pronunciation_scores(user_id, language_code, source, pronunciation, accuracy, fluency,
                                              completeness, prosody, weak_words)
  select p_user_id, s.language_code, s.source, s.pronunciation, s.accuracy, s.fluency, s.completeness, s.prosody,
         coalesce(s.weak_words, '[]'::jsonb)
    from jsonb_populate_record(null::v3.learner_pronunciation_scores, p_score) s;
  return true;
end $$;

create function v3.record_consented_speech_activity(p_entry jsonb, p_request_kind text)
returns boolean language plpgsql security invoker set search_path = '' as $$
begin
  perform 1 from v3.learner_agent_consent where user_id = (p_entry->>'user_id')::uuid and voice_consent for share;
  if not found then return false; end if;
  return v3.record_activity_with_closure(p_entry, p_request_kind);
end $$;

revoke all on function v3.record_consented_pronunciation(uuid, jsonb) from public, anon, authenticated;
revoke all on function v3.record_consented_speech_activity(jsonb, text) from public, anon, authenticated;
grant execute on function v3.record_consented_pronunciation(uuid, jsonb) to service_role;
grant execute on function v3.record_consented_speech_activity(jsonb, text) to service_role;
