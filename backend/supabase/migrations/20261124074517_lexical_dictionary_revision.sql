create table v3.dictionary_revisions (
  language_code text primary key references v3.languages(code) on delete cascade,
  revision uuid not null
);
insert into v3.dictionary_revisions(language_code, revision)
select code, gen_random_uuid() from v3.languages;
alter table v3.dictionary_revisions enable row level security;
revoke all on v3.dictionary_revisions from public, anon, authenticated;
grant select, insert, update on v3.dictionary_revisions to service_role;

create function v3.mark_dictionary_revision()
returns trigger language plpgsql security invoker set search_path = '' as $$
declare
  languages text[];
begin
  if tg_op = 'INSERT' then
    select array_agg(distinct language_code) into languages from changed_entries;
  elsif tg_op = 'DELETE' then
    select array_agg(distinct language_code) into languages from old_entries;
  elsif tg_op = 'TRUNCATE' then
    select array_agg(code) into languages from v3.languages;
  else
    select array_agg(language_code) into languages from (
      select language_code from old_entries union select language_code from changed_entries
    ) touched;
  end if;

  insert into v3.dictionary_revisions(language_code, revision)
  select language, gen_random_uuid() from unnest(languages) language order by language
  on conflict (language_code) do update set revision = excluded.revision;
  return null;
end $$;

create trigger mark_dictionary_insert after insert on v3.dictionary_entries
referencing new table as changed_entries for each statement execute function v3.mark_dictionary_revision();
create trigger mark_dictionary_update after update on v3.dictionary_entries
referencing old table as old_entries new table as changed_entries
for each statement execute function v3.mark_dictionary_revision();
create trigger mark_dictionary_delete after delete on v3.dictionary_entries
referencing old table as old_entries for each statement execute function v3.mark_dictionary_revision();
create trigger mark_dictionary_truncate after truncate on v3.dictionary_entries
for each statement execute function v3.mark_dictionary_revision();
revoke all on function v3.mark_dictionary_revision() from public, anon, authenticated;

alter table v3.video_lexical_profiles add column dictionary_revision uuid;

create or replace function v3.publish_lexical_profile(p_profile jsonb, p_lexemes jsonb)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare snapshot v3.video_lexical_profiles%rowtype;
        actual_hash text;
        current_revision uuid;
        tokens bigint;
begin
  snapshot := jsonb_populate_record(null::v3.video_lexical_profiles, p_profile);
  if snapshot.dictionary_revision is not null then
    select revision into current_revision from v3.dictionary_revisions
     where language_code = snapshot.language_code for share;
    if not found or snapshot.dictionary_revision is distinct from current_revision then return false; end if;
  end if;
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
      transcript_id, language_code, profile_version, token_count, proper_noun_count, speech_ms, source_hash, dictionary_revision)
    values (snapshot.transcript_id, snapshot.language_code, snapshot.profile_version, snapshot.token_count,
            snapshot.proper_noun_count, snapshot.speech_ms, snapshot.source_hash, snapshot.dictionary_revision)
    on conflict (transcript_id) do update set
      language_code = excluded.language_code, profile_version = excluded.profile_version,
      token_count = excluded.token_count, proper_noun_count = excluded.proper_noun_count,
      speech_ms = excluded.speech_ms, source_hash = excluded.source_hash, dictionary_revision = excluded.dictionary_revision, built_at = now();
  return true;
end
$$;

create or replace function v3.read_lexical_profiles(p_transcript_ids uuid[])
returns table(profile jsonb, lexemes jsonb)
language sql stable security invoker set search_path = '' as $$
  select to_jsonb(p) || jsonb_build_object('current_dictionary_revision', r.revision), coalesce(
    (select jsonb_agg(to_jsonb(l) - 'transcript_id' order by l.lexeme)
     from v3.video_lexemes l where l.transcript_id = p.transcript_id), '[]'::jsonb)
  from v3.video_lexical_profiles p
  left join v3.dictionary_revisions r on r.language_code = p.language_code
  where p.transcript_id = any(p_transcript_ids)
$$;
