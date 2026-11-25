-- Publish the derived profile and its rows together and read them from one PostgreSQL snapshot.
create function v3.publish_lexical_profile(p_profile jsonb, p_lexemes jsonb)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare snapshot v3.video_lexical_profiles%rowtype;
        actual_hash text;
        tokens bigint;
begin
  snapshot := jsonb_populate_record(null::v3.video_lexical_profiles, p_profile);
  perform 1 from v3.video_transcripts
    where id = snapshot.transcript_id and language_code = snapshot.language_code for update;
  if not found then return false; end if;

  select encode(extensions.digest(convert_to(
    '[' || coalesce(string_agg('[' || start_ms || ',' || end_ms || ',' || to_json(text)::text || ']',
                               ',' order by sequence_number), '') || ']', 'UTF8'), 'sha256'), 'hex')
    into actual_hash from v3.transcript_segments where transcript_id = snapshot.transcript_id;
  if snapshot.source_hash is distinct from actual_hash then return false; end if;
  select coalesce(sum(occurrences), 0) into tokens from jsonb_populate_recordset(null::v3.video_lexemes, p_lexemes);
  if tokens is distinct from snapshot.token_count then
    raise exception 'lexical_profile_token_mismatch' using errcode = '22023';
  end if;

  delete from v3.video_lexemes where transcript_id = snapshot.transcript_id;
  insert into v3.video_lexemes(transcript_id, lexeme, level_label, matched, occurrences, level_derived)
    select snapshot.transcript_id, l.lexeme, l.level_label, l.matched, l.occurrences, l.level_derived
      from jsonb_populate_recordset(null::v3.video_lexemes, p_lexemes) l;
  insert into v3.video_lexical_profiles(
      transcript_id, language_code, profile_version, token_count, proper_noun_count, speech_ms, source_hash)
    values (snapshot.transcript_id, snapshot.language_code, snapshot.profile_version, snapshot.token_count,
            snapshot.proper_noun_count, snapshot.speech_ms, snapshot.source_hash)
    on conflict (transcript_id) do update set
      language_code = excluded.language_code, profile_version = excluded.profile_version,
      token_count = excluded.token_count, proper_noun_count = excluded.proper_noun_count,
      speech_ms = excluded.speech_ms, source_hash = excluded.source_hash, built_at = now();
  return true;
end
$$;

create function v3.read_lexical_profiles(p_transcript_ids uuid[])
returns table(profile jsonb, lexemes jsonb)
language sql stable security invoker set search_path = '' as $$
  select to_jsonb(p), coalesce(
    (select jsonb_agg(to_jsonb(l) - 'transcript_id' order by l.lexeme)
     from v3.video_lexemes l where l.transcript_id = p.transcript_id), '[]'::jsonb)
  from v3.video_lexical_profiles p where p.transcript_id = any(p_transcript_ids)
$$;

revoke all on function v3.publish_lexical_profile(jsonb, jsonb) from public, anon, authenticated;
revoke all on function v3.read_lexical_profiles(uuid[]) from public, anon, authenticated;
grant execute on function v3.publish_lexical_profile(jsonb, jsonb) to service_role;
grant execute on function v3.read_lexical_profiles(uuid[]) to service_role;
