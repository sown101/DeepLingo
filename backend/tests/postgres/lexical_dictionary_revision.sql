begin;
do $$
declare
  entry_id uuid := gen_random_uuid();
  video_id uuid := gen_random_uuid();
  track_id uuid := gen_random_uuid();
  revision_before uuid;
  revision_after uuid;
  other_language_revision uuid;
  profile jsonb;
  rebuilt boolean;
  lexemes jsonb := '[{"lexeme":"fixture","matched":true,"occurrences":1,"level_derived":false}]';
begin
  insert into v3.videos(id, external_video_id, original_language_code, title)
  values (video_id, 'lexical-audit-fixture', 'en', 'Fixture');
  insert into v3.video_transcripts(id, video_id, language_code, source, is_original)
  values (track_id, video_id, 'en', 'manual', true);
  insert into v3.transcript_segments(transcript_id, sequence_number, start_ms, end_ms, text)
  values (track_id, 1, 0, 1000, 'Fixture.');
  insert into v3.dictionary_entries(id, language_code, headword, normalized_headword, definitions)
  values (entry_id, 'en', 'fixture audit word', 'fixture audit word', '[{"sense_id":"sense","text":"original"}]');
  select revision into revision_before from v3.dictionary_revisions where language_code = 'en';
  select revision into other_language_revision from v3.dictionary_revisions where language_code = 'zh';
  profile := jsonb_build_object('transcript_id', track_id, 'language_code', 'en', 'profile_version', 1,
    'token_count', 1, 'proper_noun_count', 0, 'speech_ms', 1000, 'dictionary_revision', revision_before,
    'source_hash', encode(extensions.digest(convert_to('[[0,1000,"Fixture."]]', 'UTF8'), 'sha256'), 'hex'));
  if not v3.publish_lexical_profile(profile, lexemes) then
    raise exception 'The current dictionary revision should be publishable';
  end if;

  update v3.dictionary_entries set definitions = '[{"sense_id":"sense","text":"changed"}]' where id = entry_id;
  select revision into revision_after from v3.dictionary_revisions where language_code = 'en';
  if revision_after = revision_before
     or other_language_revision is distinct from (select revision from v3.dictionary_revisions where language_code = 'zh')
     or v3.publish_lexical_profile(profile, lexemes)
     or not exists (select 1 from v3.read_lexical_profiles(array[track_id]) read_snapshot
                    where read_snapshot.profile->>'current_dictionary_revision' = revision_after::text
                      and read_snapshot.profile->>'dictionary_revision' = revision_before::text) then
    raise exception 'Changing a dictionary entry must invalidate stale publishes and reads in its language';
  end if;

  rebuilt := v3.publish_lexical_profile(profile || jsonb_build_object('dictionary_revision', revision_after), lexemes);
  if not rebuilt
     or not exists (select 1 from v3.read_lexical_profiles(array[track_id]) read_snapshot
                    where read_snapshot.profile->>'current_dictionary_revision' =
                          read_snapshot.profile->>'dictionary_revision') then
    raise exception 'Rebuilding against the latest dictionary must replace the stale snapshot';
  end if;
end $$;
rollback;
