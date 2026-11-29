begin;
do $$
declare
  learner uuid := gen_random_uuid();
  another uuid := gen_random_uuid();
  visible_concept uuid := gen_random_uuid();
  private_concept uuid := gen_random_uuid();
  snapshot jsonb;
begin
  insert into auth.users(id) values (learner), (another);
  insert into v3.profiles(id, display_name) values (learner, 'Export fixture'), (another, 'Other fixture')
    on conflict (id) do update set display_name = excluded.display_name;
  insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
    values (visible_concept, 'en', 'vocabulary', 'visible label', 'visible label', 'visible label'),
           (private_concept, 'en', 'vocabulary', 'other label', 'other label', 'other label');
  insert into v3.saved_concepts(user_id, concept_id, language_code, status, explicit, activated_at)
    values (learner, visible_concept, 'en', 'active', true, now()),
           (another, private_concept, 'en', 'active', true, now());
  insert into v3.learner_activity_log(user_id, language_code, kind, client_event_id, outcome)
    select learner, 'en', 'video_watched', 'bulk-fixture:' || number, 'done' from generate_series(1, 1001) number;
  insert into v3.learner_activity_log(user_id, language_code, kind, client_event_id, outcome)
    values (another, 'en', 'video_watched', 'other-fixture', 'done');

  snapshot := v3.read_learner_export_snapshot(learner);
  if jsonb_array_length(snapshot->'learner_activity_log') <> 1001
     or snapshot->'learner_activity_log' @> jsonb_build_array(jsonb_build_object('user_id', another))
     or snapshot->'profiles'->0->>'display_name' is distinct from 'Export fixture'
     or snapshot->'concepts' is distinct from jsonb_build_array(
        jsonb_build_object('id', visible_concept, 'canonical_text', 'visible label'))
     or snapshot->'saved_concepts'->0->>'concept_id' is distinct from visible_concept::text
     or jsonb_array_length(snapshot->'saved_concepts') <> 1
     or (snapshot->'learner_activity_log'->0) ? 'review_receipt' then
    raise exception 'Snapshot must include all scoped rows and exclude foreign and internal data';
  end if;
  if not exists (select 1 from pg_proc where oid = 'v3.read_learner_export_snapshot(uuid)'::regprocedure
                   and provolatile = 's' and not prosecdef)
     or has_function_privilege('authenticated', 'v3.read_learner_export_snapshot(uuid)', 'execute') then
    raise exception 'Snapshot must use one read snapshot and only be callable from the backend';
  end if;
end $$;
rollback;
