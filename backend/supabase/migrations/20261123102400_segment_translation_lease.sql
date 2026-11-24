-- One request per transcript version and target language may generate missing translations.
create table v3.segment_translation_leases (
  transcript_id uuid not null references v3.video_transcripts(id) on delete cascade,
  language_code text not null references v3.languages(code),
  token uuid not null,
  expires_at timestamptz not null,
  primary key (transcript_id, language_code)
);
alter table v3.segment_translation_leases enable row level security;
revoke all on v3.segment_translation_leases from public, anon, authenticated;
grant select, insert, update, delete on v3.segment_translation_leases to service_role;

create function v3.claim_segment_translation(p_transcript_id uuid, p_language_code text)
returns uuid language sql security invoker set search_path = '' as $$
  insert into v3.segment_translation_leases(transcript_id, language_code, token, expires_at)
  select t.id, p_language_code, gen_random_uuid(), clock_timestamp() + interval '10 minutes'
    from v3.video_transcripts t where t.id = p_transcript_id and t.is_current
  on conflict (transcript_id, language_code) do update
    set token = excluded.token, expires_at = excluded.expires_at
    where segment_translation_leases.expires_at <= clock_timestamp()
  returning token;
$$;

create function v3.release_segment_translation(p_transcript_id uuid, p_language_code text, p_token uuid)
returns void language sql security invoker set search_path = '' as $$
  delete from v3.segment_translation_leases
    where transcript_id = p_transcript_id and language_code = p_language_code and token = p_token;
$$;

create function v3.store_claimed_segment_translations(
  p_transcript_id uuid, p_language_code text, p_token uuid, p_rows jsonb
) returns integer language plpgsql security invoker set search_path = '' as $$
declare inserted integer;
begin
  perform 1 from v3.segment_translation_leases l
    join v3.video_transcripts t on t.id = l.transcript_id and t.is_current
    where l.transcript_id = p_transcript_id and l.language_code = p_language_code
      and l.token = p_token and l.expires_at > clock_timestamp()
    for share of t, l;
  if not found then return 0; end if;

  insert into v3.segment_translations(transcript_segment_id, language_code, text, source, provider_metadata)
  select r.transcript_segment_id, p_language_code, r.text, 'ai', r.provider_metadata
    from jsonb_populate_recordset(null::v3.segment_translations, p_rows) r
    join v3.transcript_segments s on s.id = r.transcript_segment_id and s.transcript_id = p_transcript_id
  on conflict (transcript_segment_id, language_code) do nothing;
  get diagnostics inserted = row_count;
  return inserted;
end $$;

revoke all on function v3.claim_segment_translation(uuid, text) from public, anon, authenticated;
revoke all on function v3.release_segment_translation(uuid, text, uuid) from public, anon, authenticated;
revoke all on function v3.store_claimed_segment_translations(uuid, text, uuid, jsonb) from public, anon, authenticated;
grant execute on function v3.claim_segment_translation(uuid, text) to service_role;
grant execute on function v3.release_segment_translation(uuid, text, uuid) to service_role;
grant execute on function v3.store_claimed_segment_translations(uuid, text, uuid, jsonb) to service_role;
