-- Close the SQL CHECK NULL gap and keep grammar lesson retries bound to their original event.
alter table v3.learner_activity_log
  add constraint learner_activity_log_item_pair_check check ((item_type is null) = (item_id is null));

create or replace function v3.record_grammar_answer(p_user_id uuid, p_language_code text, p_grammar_key text,
                                                    p_log jsonb)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  existing v3.learner_activity_log%rowtype;
  event_id text := p_log->>'client_event_id';
  correct boolean := p_log->>'outcome' = 'correct';
  closed integer := 0;
begin
  if event_id is null or char_length(event_id) not between 1 and 200
     or p_log->>'outcome' not in ('correct', 'incorrect') or char_length(p_grammar_key) not between 1 and 80 then
    raise exception 'invalid_grammar_answer';
  end if;
  perform pg_advisory_xact_lock(hashtextextended(p_user_id::text || ':' || event_id, 0));
  select * into existing from v3.learner_activity_log where user_id = p_user_id and client_event_id = event_id;
  if found then
    if existing.kind is distinct from 'grammar_exercise' or existing.item_type is distinct from 'grammar_point'
       or existing.item_id is distinct from p_grammar_key or existing.language_code is distinct from p_language_code
       or existing.detail->>'question_id' is distinct from p_log->'detail'->>'question_id'
       or (existing.detail ? 'selected_option_id'
           and existing.detail->>'selected_option_id' is distinct from p_log->'detail'->>'selected_option_id') then
      return jsonb_build_object('status', 'event_conflict');
    end if;
    return jsonb_build_object('status', 'duplicate', 'outcome', existing.outcome, 'detail', existing.detail);
  end if;
  insert into v3.learner_activity_log(user_id, language_code, client_event_id, kind, item_type, item_id, source_type,
                                      outcome, detail)
    values (p_user_id, p_language_code, event_id, 'grammar_exercise', 'grammar_point', p_grammar_key, 'notebook',
            p_log->>'outcome', coalesce(p_log->'detail', '{}'::jsonb));
  insert into v3.learner_grammar_progress as g
      (user_id, language_code, grammar_key, attempts, correct_count, last_attempt_at, last_correct_at)
    values (p_user_id, p_language_code, p_grammar_key, 1, case when correct then 1 else 0 end, now(),
            case when correct then now() end)
    on conflict (user_id, language_code, grammar_key) do update set
      attempts = g.attempts + 1, correct_count = g.correct_count + excluded.correct_count,
      last_attempt_at = excluded.last_attempt_at, last_correct_at = coalesce(excluded.last_correct_at, g.last_correct_at),
      updated_at = now();
  if correct then
    update v3.learner_study_requests set status = 'done', closed_at = now()
     where user_id = p_user_id and language_code = p_language_code and item_type = 'grammar_point'
       and item_id = p_grammar_key and status = 'open';
    get diagnostics closed = row_count;
  end if;
  return jsonb_build_object('status', 'recorded', 'requests_closed', closed);
end $$;

create or replace function v3.record_grammar_lesson(p_user_id uuid, p_language_code text, p_grammar_key text,
                                                    p_client_event_id text)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  learned timestamptz;
  existing v3.learner_activity_log%rowtype;
begin
  if p_client_event_id is null or char_length(p_client_event_id) not between 1 and 200
     or char_length(p_grammar_key) not between 1 and 80 then
    raise exception 'invalid_grammar_lesson';
  end if;
  perform pg_advisory_xact_lock(hashtextextended(p_user_id::text || ':' || p_client_event_id, 0));
  insert into v3.learner_activity_log(user_id, language_code, client_event_id, kind, item_type, item_id, source_type,
                                      outcome)
    values (p_user_id, p_language_code, p_client_event_id, 'grammar_lesson', 'grammar_point', p_grammar_key,
            'notebook', 'done')
    on conflict (user_id, client_event_id) do nothing;
  if not found then
    select * into existing from v3.learner_activity_log
      where user_id = p_user_id and client_event_id = p_client_event_id;
    if existing.kind is distinct from 'grammar_lesson' or existing.item_type is distinct from 'grammar_point'
       or existing.item_id is distinct from p_grammar_key or existing.language_code is distinct from p_language_code then
      return jsonb_build_object('status', 'event_conflict');
    end if;
    select lesson_learned_at into learned from v3.learner_grammar_progress
      where user_id = p_user_id and language_code = p_language_code and grammar_key = p_grammar_key;
    return jsonb_build_object('status', 'duplicate', 'lesson_learned_at', coalesce(learned, existing.occurred_at));
  end if;
  insert into v3.learner_grammar_progress as g (user_id, language_code, grammar_key, lesson_learned_at)
    values (p_user_id, p_language_code, p_grammar_key, now())
    on conflict (user_id, language_code, grammar_key) do update set
      lesson_learned_at = coalesce(g.lesson_learned_at, excluded.lesson_learned_at), updated_at = now()
    returning g.lesson_learned_at into learned;
  return jsonb_build_object('status', 'recorded', 'lesson_learned_at', learned);
end $$;
