begin;
do $$
declare
  learner uuid := gen_random_uuid();
  other uuid := gen_random_uuid();
  word uuid := gen_random_uuid();
  group_id uuid;
  saved_id uuid;
  snapshot bigint;
  first_row jsonb;
  second_row jsonb;
  speaking uuid := gen_random_uuid();
  token uuid;
begin
  insert into auth.users(id) values (learner), (other);
  insert into v3.profiles(id) values (learner), (other) on conflict (id) do nothing;
  insert into v3.concepts(id, language_code, type, canonical_text, normalized_text, sense_key)
  values (word, 'en', 'vocabulary', 'reserved', 'reserved', 'target revision fixture');
  insert into v3.saved_concepts(user_id, concept_id, language_code, rung, activated_at)
  values (learner, word, 'en', 4, now()) returning id, rung_revision into saved_id, snapshot;

  insert into v3.target_events(user_id, concept_id, kind, outcome, event_key)
  values (learner, word, 'spontaneous_use', 'incorrect', 'fixture:failed-use');
  update v3.saved_concepts set rung = 2 where id = saved_id and rung_revision = snapshot;
  if found then raise exception 'A snapshot before new evidence overwrote the rung'; end if;
  select rung_revision into snapshot from v3.saved_concepts where id = saved_id;
  update v3.saved_concepts set rung = 3 where id = saved_id and rung_revision = snapshot;
  if not found or (select rung from v3.saved_concepts where id = saved_id) <> 3 then
    raise exception 'A current snapshot should be able to lower the rung';
  end if;
  update v3.saved_concepts set rung = 5 where id = saved_id and rung_revision = snapshot;
  if found then raise exception 'A stale projection overwrote a newer calculation'; end if;

  insert into v3.word_groups(user_id, language_code, name) values (learner, 'en', 'Import order')
    returning id into group_id;
  first_row := v3.add_word_group_import_row(group_id, learner, 'first', null, 'unresolved', '[]');
  second_row := v3.add_word_group_import_row(group_id, learner, 'second', null, 'unresolved', '[]');
  if (first_row->>'position', second_row->>'position') is distinct from ('1', '2')
    or v3.add_word_group_import_row(group_id, other, 'foreign', null, 'unresolved', '[]') is not null then
    raise exception 'Import positions must advance under the group owner';
  end if;

  insert into v3.speaking_sessions(id, user_id, language_code, context_key, targets, status, occurred_at, expires_at)
  values (speaking, learner, 'en', 'topic:fixture', jsonb_build_array(jsonb_build_object('concept_id', word, 'text', 'reserved')), 'projecting', now(), now() + interval '6 minutes');
  for iteration in 1..3 loop
    token := v3.claim_speaking_projection(speaking);
    if token is null or v3.claim_speaking_projection(speaking) is not null
       or v3.finish_speaking_projection(speaking, gen_random_uuid(), true) is not null then
      raise exception 'A projecting session must have only one current lease';
    end if;
    if v3.finish_speaking_projection(speaking, token, false)
       is distinct from (case when iteration < 3 then 'projecting' else 'failed' end) then
      raise exception 'Projection must stop after the third unsuccessful lease';
    end if;
  end loop;
  if exists (select 1 from v3.recoverable_speaking_sessions() where id = speaking) then
    raise exception 'A terminal projection should not be requeued';
  end if;
end $$;
rollback;

-- Two independent connections race to append to the same list.
create extension if not exists dblink with schema extensions;
insert into auth.users(id) values ('192424a1-cfaf-4bda-921c-d1f0d24bd6d0');
insert into v3.profiles(id) values ('192424a1-cfaf-4bda-921c-d1f0d24bd6d0') on conflict do nothing;
insert into v3.word_groups(id, user_id, language_code, name) values (
  '5e03ffe6-5265-47c6-afdb-a94faf9caa92', '192424a1-cfaf-4bda-921c-d1f0d24bd6d0', 'en', 'Concurrent ordering');

do $$
declare
  learner uuid := '192424a1-cfaf-4bda-921c-d1f0d24bd6d0';
  list_id uuid := '5e03ffe6-5265-47c6-afdb-a94faf9caa92';
  connection text := format('dbname=%s', current_database());
  statement text := 'select v3.add_word_group_import_row(%L, %L, %L, null, %L, %L)';
begin
  perform extensions.dblink_connect('import_a', connection);
  perform extensions.dblink_connect('import_b', connection);
  perform extensions.dblink_send_query('import_a', format(statement, list_id, learner, 'harbour', 'unresolved', '[]'));
  perform extensions.dblink_send_query('import_b', format(statement, list_id, learner, 'airport', 'unresolved', '[]'));
  perform result from extensions.dblink_get_result('import_a') as response(result jsonb);
  perform result from extensions.dblink_get_result('import_b') as response(result jsonb);
  perform extensions.dblink_disconnect('import_a');
  perform extensions.dblink_disconnect('import_b');
  if (select array_agg(position order by position) from v3.word_group_import_rows where group_id = list_id)
       is distinct from array[1,2] then
    raise exception 'Concurrent imports did not preserve both position assignments';
  end if;
end $$;

delete from auth.users where id = '192424a1-cfaf-4bda-921c-d1f0d24bd6d0';
