begin;

do $$
declare
  learner uuid := gen_random_uuid();
  another uuid := gen_random_uuid();
  concept uuid := gen_random_uuid();
  saved_word uuid;
  word_list uuid;
  session uuid := gen_random_uuid();
  video uuid := gen_random_uuid();
  pending_video uuid := gen_random_uuid();
  dict_entry uuid := gen_random_uuid();
  waiting uuid;
  job jsonb;
  worker_track jsonb;
  system_id uuid;
  plan uuid;
  proposal uuid;
  old_edit uuid;
  new_edit uuid;
  notes jsonb;
  other_video uuid := gen_random_uuid();
  track uuid := gen_random_uuid();
  segment uuid := gen_random_uuid();
  item uuid;
  started timestamptz := now() - interval '2 minutes';
  lease uuid;
  replacement uuid;
  first_request jsonb;
  second_request jsonb;
  profile jsonb;
  result jsonb;
  turn jsonb;
begin
  insert into auth.users(id) values (learner), (another);
  insert into v3.profiles(id) values (learner), (another) on conflict do nothing;
  insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
    values (concept, 'en', 'vocabulary', 'fixture', 'fixture', 'integrity fixture');
  insert into v3.saved_concepts(user_id, concept_id, language_code, status, explicit, activated_at)
    values (another, concept, 'en', 'active', true, now()) returning id into saved_word;
  insert into v3.word_groups(user_id, language_code, name) values (learner, 'en', 'fixture')
    returning id into word_list;

  begin
    insert into v3.word_group_items(group_id, saved_concept_id) values (word_list, saved_word);
    raise exception 'Cross-learner membership was accepted';
  exception when foreign_key_violation then null;
  end;
  begin
    insert into v3.word_group_import_rows(group_id, user_id, position, raw_text, resolution)
      values (word_list, another, 1, 'fixture', 'unresolved');
    raise exception 'Cross-learner import row was accepted';
  exception when foreign_key_violation then null;
  end;

  update v3.concepts set metadata = jsonb_build_object('dictionary_entry_id', dict_entry, 'dictionary_sense_id', 'fixture')
    where id = concept;
  insert into v3.word_group_import_rows(group_id, user_id, position, raw_text, resolution, candidates)
    values (word_list, learner, 1, 'fixture', 'ambiguous',
            jsonb_build_array(jsonb_build_object('entry_id', dict_entry, 'sense_id', 'fixture')))
    returning id into waiting;
  result := v3.resolve_word_group_import_row(learner, word_list, waiting, concept, dict_entry, 'fixture', null, 40);
  if result->>'user_id' is distinct from learner::text then raise exception 'Import was not resolved'; end if;
  if v3.resolve_word_group_import_row(learner, word_list, waiting, concept, dict_entry, 'fixture', null, 40) is not null
     or (select count(*) from v3.word_group_items where group_id = word_list) <> 1 then
    raise exception 'The waiting row was applied more than once';
  end if;

  first_request := v3.create_deduped_study_request(learner, 'en', 'word_review', 'concept',
    concept::text, null, 'system', now() - interval '7 days');
  second_request := v3.create_deduped_study_request(learner, 'en', 'word_review', 'concept',
    concept::text, null, 'system', now() - interval '7 days');
  if first_request->>'created' is distinct from 'true'
     or second_request->>'created' is distinct from 'false'
     or first_request->'request'->>'id' is distinct from second_request->'request'->>'id' then
    raise exception 'Creation did not reuse the open request';
  end if;
  result := jsonb_build_object('user_id', learner, 'language_code', 'en', 'client_event_id', 'audit:closure',
                               'kind', 'choice', 'outcome', 'correct', 'item_type', 'concept',
                               'item_id', concept, 'detail', '{}'::jsonb);
  if not v3.record_activity_with_closure(result, 'word_review') then
    raise exception 'Activity was not recorded';
  end if;
  if v3.record_activity_with_closure(result, 'word_review')
     or not exists (select 1 from v3.learner_study_requests where user_id = learner and status = 'done') then
    raise exception 'Answer retry did not preserve the committed closure';
  end if;

  turn := jsonb_build_array(jsonb_build_object('session_id', session, 'turn_index', 0,
    'language_code', 'en', 'assistance_level', 0, 'learner_text', 'Synthetic sentence.',
    'word_scores', '[]'::jsonb, 'grammar_errors', '[]'::jsonb, 'occurred_at', started));
  if v3.keep_consented_speech_transcripts(learner, turn) <> 0
     or v3.record_consented_personalization_signal(learner, 'en', 'topic', 'food', false) then
    raise exception 'Consent-free writes were accepted';
  end if;
  insert into v3.learner_agent_consent(user_id, voice_consent, transcript_consent)
    values (learner, true, true);
  if v3.keep_consented_speech_transcripts(learner, turn) <> 1
     or not v3.record_consented_personalization_signal(learner, 'en', 'topic', 'food', false) then
    raise exception 'Consented writes were refused';
  end if;
  notes := jsonb_build_array(jsonb_build_object('session_id', session, 'turn_index', 0));
  if v3.add_agent_memory_with_evidence(another, 'goal', 'Fixture summary', null, 40, notes, 'consolidated') is not null then
    raise exception 'An unrelated learner could attach the transcript to a note';
  end if;
  if v3.add_agent_memory_with_evidence(learner, 'goal', 'Fixture summary', null, 40, notes, 'consolidated') is null then
    raise exception 'A note could not refer to consented existing evidence';
  end if;
  update v3.learner_agent_consent set transcript_consent = false, voice_consent = false where user_id = learner;
  if v3.add_agent_memory_with_evidence(learner, 'goal', 'Fixture summary', null, 40, notes, 'consolidated') is not null then
    raise exception 'Transcript evidence could still be used after revocation';
  end if;
  if v3.keep_consented_speech_transcripts(learner, turn) <> 0
     or v3.record_consented_personalization_signal(learner, 'en', 'topic', 'food', false) then
    raise exception 'Revoked consent still allowed a write';
  end if;

  insert into v3.speaking_sessions(id, user_id, language_code, context_key, targets, occurred_at, expires_at)
    values (session, learner, 'en', 'audit', jsonb_build_array(jsonb_build_object('concept_id', concept, 'text', 'fixture')),
            started, started + interval '15 minutes');
  lease := v3.claim_speaking_event_analysis(session);
  if lease is null or v3.claim_speaking_event_analysis(session) is not null then
    raise exception 'Active processing lease was not exclusive';
  end if;
  update v3.speaking_sessions set analysis_lease_until = started where id = session;
  replacement := v3.claim_speaking_event_analysis(session);
  if replacement is null or replacement = lease then raise exception 'Expired lease was not reclaimed'; end if;
  perform v3.complete_claimed_speaking_session(session, lease, '[]', 'fixture');
  if (select status from v3.speaking_sessions where id = session) is distinct from 'processing' then
    raise exception 'Stale worker affected the replacement worker';
  end if;
  perform v3.complete_claimed_speaking_session(session, replacement, '[]', 'fixture');
  if (select status from v3.speaking_sessions where id = session) is distinct from 'failed' then
    raise exception 'Analysis completed after voice consent was withdrawn';
  end if;

  insert into v3.companion_plans(user_id, language_code, plan_day, intro, text_source)
    values (learner, 'en', current_date, 'Fixture', 'template') returning id into plan;
  insert into v3.companion_proposals(plan_id, user_id, position, kind, minutes, reason)
    values (plan, learner, 0, 'review', 5, 'Fixture') returning id into proposal;
  if v3.undo_companion_plan_edit(learner, proposal, gen_random_uuid(), 'added') then
    raise exception 'A normal proposal was undone without an edit';
  end if;
  old_edit := v3.apply_companion_plan_edit(learner, proposal, 'removed', 'open');
  if old_edit is null or not v3.undo_companion_plan_edit(learner, proposal, old_edit, 'removed')
     or not v3.undo_companion_plan_edit(learner, proposal, old_edit, 'removed') then
    raise exception 'Undo of the exact edit was not idempotent';
  end if;
  new_edit := v3.apply_companion_plan_edit(learner, proposal, 'removed', 'open');
  if new_edit is null or v3.undo_companion_plan_edit(learner, proposal, old_edit, 'removed')
     or v3.undo_companion_plan_edit(another, proposal, new_edit, 'removed') then
    raise exception 'Stale or foreign action card could undo the current edit';
  end if;

  insert into v3.videos(id, external_video_id, original_language_code, title, processing_status)
    values (video, 'audit000001', 'en', 'Integrity fixture', 'transcript_ready'),
           (pending_video, 'audit000002', 'en', 'Budget fixture', 'pending'),
           (other_video, 'audit000003', 'en', 'Other budget fixture', 'pending');
  result := v3.admit_budgeted_video_import(learner, pending_video, 1, 3600);
  if result->>'intent_id' is null then raise exception 'Initial budgeted admission did not accept work'; end if;
  job := v3.claim_leased_content_work((result->>'intent_id')::uuid, null, 2100);
  if job->>'claim_token' is null then raise exception 'Transcript work was not claimed'; end if;
  worker_track := v3.write_claimed_transcript_track((job->>'id')::uuid, (job->>'claim_token')::uuid,
    (job->>'claim_epoch')::bigint, jsonb_build_object('video_id', pending_video, 'language_code', 'en',
                                                    'source', 'caption_track', 'is_original', true));
  result := v3.write_claimed_transcript_segments((job->>'id')::uuid, (job->>'claim_token')::uuid,
    (job->>'claim_epoch')::bigint, jsonb_build_array(
      jsonb_build_object('transcript_id', worker_track->>'id', 'sequence_number', 2, 'start_ms', 1000, 'end_ms', 2000, 'text', 'Second'),
      jsonb_build_object('transcript_id', worker_track->>'id', 'sequence_number', 1, 'start_ms', 0, 'end_ms', 1000, 'text', 'First')));
  if result->0->>'text' is distinct from 'Second' or result->1->>'text' is distinct from 'First' then
    raise exception 'Fenced segment write did not preserve input order';
  end if;
  insert into v3.romanization_systems(language_code, code, name) values ('en', 'audit', 'Fixture') returning id into system_id;
  result := v3.write_claimed_segment_romanizations((job->>'id')::uuid, (job->>'claim_token')::uuid,
    (job->>'claim_epoch')::bigint, jsonb_build_array(
      jsonb_build_object('transcript_segment_id', result->0->>'id', 'romanization_system_id', system_id,
                         'text', 'Second', 'source', 'hybrid')));
  if result->0->>'text' is distinct from 'Second' then raise exception 'Fenced romanization was not written'; end if;
  result := v3.replace_claimed_transcript_segments((job->>'id')::uuid, (job->>'claim_token')::uuid,
    (job->>'claim_epoch')::bigint, jsonb_build_array(
      jsonb_build_object('transcript_id', worker_track->>'id', 'sequence_number', 1,
                         'start_ms', 0, 'end_ms', 1000, 'text', 'Updated fixture')));
  if result->0->>'text' is distinct from 'Updated fixture'
     or (select count(*) from v3.transcript_segments where transcript_id = (worker_track->>'id')::uuid) <> 1 then
    raise exception 'Retry combined old and new transcript rows';
  end if;
  if v3.record_content_work_failure((job->>'id')::uuid, (job->>'claim_token')::uuid, (job->>'claim_epoch')::bigint,
                                    'transient', 'ai_budget_exhausted', true) is distinct from 'pending' then
    raise exception 'Local budget exhaustion was not rescheduled';
  end if;
  if not exists (select 1 from v3.video_work_intents where id = (job->>'id')::uuid
    and next_retry_at >= ((date_trunc('day', now() at time zone 'UTC') + interval '1 day') at time zone 'UTC')) then
    raise exception 'Budget exhaustion retried before the next UTC day';
  end if;

  result := v3.admit_budgeted_video_import(learner, other_video, 1, 3600);
  if result->'budget'->>'allowed' is distinct from 'false'
     or exists (select 1 from v3.learner_videos where user_id = learner and video_id = other_video)
     or exists (select 1 from v3.video_work_intents where video_id = other_video)
     or exists (select 1 from v3.learner_new_video_imports where user_id = learner and video_id = other_video) then
    raise exception 'Budget refusal left artifacts of an admission';
  end if;

  insert into v3.learner_videos(user_id, video_id) values (learner, video) returning id into item;
  insert into v3.video_transcripts(id, video_id, language_code, is_original) values (track, video, 'en', true);
  insert into v3.transcript_segments(id, transcript_id, sequence_number, start_ms, end_ms, text)
    values (segment, track, 1, 0, 1000, 'Fixture.');
  profile := jsonb_build_object('transcript_id', track, 'language_code', 'en', 'profile_version', 1,
    'token_count', 1, 'proper_noun_count', 0, 'speech_ms', 1000, 'source_hash',
    encode(extensions.digest(convert_to('[[0,1000,"Fixture."]]', 'UTF8'), 'sha256'), 'hex'));
  if not v3.publish_lexical_profile(profile, '[{"lexeme":"fixture","matched":false,"occurrences":1,"level_derived":false}]') then
    raise exception 'Current lexical profile was not published';
  end if;
  if v3.publish_lexical_profile(profile || '{"source_hash":"stale"}', '[]') then
    raise exception 'A stale lexical profile replaced the current profile';
  end if;
  if (select lexemes->0->>'lexeme' from v3.read_lexical_profiles(array[track])) is distinct from 'fixture' then
    raise exception 'Lexical profile reader omitted its matching lexemes';
  end if;

  insert into v3.learner_activity_log(user_id, language_code, client_event_id, kind, item_type, item_id,
                                     source_type, source_id, outcome, score)
    select learner, 'en', 'audit:dictation:' || n, 'dictation', 'segment', segment::text,
           'video_region', segment::text || '_' || segment::text, 'correct', 100
      from generate_series(1, 1100) n;
  result := v3.study_region_result(learner, item, segment, segment);
  if (result->>'dictation_attempts')::integer is distinct from 1100
     or (result->>'dictation_sentences')::integer is distinct from 1
     or v3.study_region_result(another, item, segment, segment)->>'status' is distinct from 'library_item_not_found'
     or v3.study_region_result(learner, item, segment, gen_random_uuid())->>'status' is distinct from 'region_not_found' then
    raise exception 'Region result returned a truncated count or accepted an unrelated region';
  end if;
end $$;

rollback;

-- Separate committed fixture so two database sessions can race the same request.
create extension if not exists dblink with schema extensions;
insert into auth.users(id) values ('d5cfba72-cffd-4d95-8c35-cf0d00245bcc');
insert into v3.profiles(id) values ('d5cfba72-cffd-4d95-8c35-cf0d00245bcc') on conflict do nothing;

do $$
declare
  learner uuid := 'd5cfba72-cffd-4d95-8c35-cf0d00245bcc';
  connection text := format('dbname=%s', current_database());
  create_request text := format(
    'select v3.create_deduped_study_request(%L, %L, %L, %L, %L, null, %L, now() - interval ''7 days'')',
    learner, 'en', 'grammar_redo', 'grammar_point', 'en.audit.concurrent', 'system');
  first jsonb;
  second jsonb;
begin
  perform extensions.dblink_connect('first_request', connection);
  perform extensions.dblink_connect('second_request', connection);
  perform extensions.dblink_send_query('first_request', create_request);
  perform extensions.dblink_send_query('second_request', create_request);
  select result into first from extensions.dblink_get_result('first_request') as received(result jsonb);
  select result into second from extensions.dblink_get_result('second_request') as received(result jsonb);
  if first->'request'->>'id' is distinct from second->'request'->>'id'
     or first->>'created' is not distinct from second->>'created'
     or (select count(*) from v3.learner_study_requests where user_id = learner) <> 1 then
    raise exception 'Concurrent requests were not deduplicated';
  end if;
  perform extensions.dblink_disconnect('first_request');
  perform extensions.dblink_disconnect('second_request');
end $$;

delete from auth.users where id = 'd5cfba72-cffd-4d95-8c35-cf0d00245bcc';
