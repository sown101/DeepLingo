-- Persist FSRS short-term steps. NULL keeps pre-migration cards readable.
alter table v3.review_states
  add column step integer,
  add constraint review_states_step_check check (
    step is null or (step >= 0 and fsrs_state in ('learning', 'relearning'))
  );

create or replace function v3.submit_review_answer(p_user_id uuid, p_concept_id uuid, p_transition jsonb, p_log jsonb)
 returns jsonb
 language plpgsql
 set search_path to ''
as $function$
declare
  existing v3.learner_activity_log%rowtype;
  r v3.review_states%rowtype;
  lang text;
  event_id text := p_log->>'client_event_id';
  pass_id text := nullif(p_log->>'source_id', '');
  previous jsonb := p_transition->'previous';
  target jsonb := p_transition->'next';
  event jsonb := p_transition->'event';
  reviewed timestamptz;
  scheduled boolean := false;
  next_due timestamptz;
  closed integer := 0;
begin
  if event_id is null or char_length(event_id) not between 1 and 200
     or p_log->>'kind' not in ('flashcard', 'choice', 'listening', 'cloze', 'pronunciation', 'writing', 'match',
                                 'order')
     or p_log->>'outcome' not in ('correct', 'incorrect', 'partial') then
    raise exception 'invalid_review_answer';
  end if;
  if p_log->>'kind' = 'pronunciation' then
    perform 1 from v3.learner_agent_consent where user_id = p_user_id and voice_consent for share;
    if not found then return jsonb_build_object('status', 'voice_consent_required'); end if;
  end if;
  perform pg_advisory_xact_lock(hashtextextended(p_user_id::text || ':' || event_id, 0));
  select * into existing from v3.learner_activity_log where user_id = p_user_id and client_event_id = event_id;
  if found then
    if existing.item_type is distinct from 'concept' or existing.item_id is distinct from p_concept_id::text
       or existing.language_code is distinct from p_log->>'language_code'
       or existing.kind is distinct from p_log->>'kind'
       or existing.source_type is distinct from 'review_deck'
       or existing.source_id is distinct from pass_id
       or (existing.detail ? 'revision' and existing.detail->>'revision' is distinct from p_log->'detail'->>'revision') then
      return jsonb_build_object('status', 'event_conflict');
    end if;
    return jsonb_build_object('status', 'duplicate', 'outcome', existing.outcome, 'score', existing.score,
                              'detail', existing.detail);
  end if;

  select c.language_code into lang from v3.concepts c where c.id = p_concept_id;
  if lang is null or lang is distinct from p_log->>'language_code' then
    return jsonb_build_object('status', 'skipped');
  end if;
  perform 1 from v3.saved_concepts sc where sc.user_id = p_user_id and sc.concept_id = p_concept_id
    and sc.status in ('active', 'backlog') and sc.explicit for update;
  if not found then
    return jsonb_build_object('status', 'skipped');
  end if;

  if p_transition is not null and jsonb_typeof(p_transition) = 'object' and not exists (
       select 1 from v3.learner_activity_log l where l.user_id = p_user_id and l.item_type = 'concept'
          and l.item_id = p_concept_id::text and l.source_type = 'review_deck' and l.source_id = pass_id
          and l.detail->>'scheduled' = 'true') then
    reviewed := (event->>'reviewed_at')::timestamptz;
    if (previous->>'user_id')::uuid is distinct from p_user_id
       or (target->>'user_id')::uuid is distinct from p_user_id
       or (previous->>'concept_id')::uuid is distinct from p_concept_id
       or (target->>'concept_id')::uuid is distinct from p_concept_id
       or previous->>'review_mode' is distinct from 'concept_to_meaning'
       or target->>'review_mode' is distinct from 'concept_to_meaning'
       or event->>'review_mode' is distinct from 'concept_to_meaning'
       or event->>'provenance' is distinct from 'review_answer'
       or (event->>'rating')::integer not between 1 and 4
       or (target->>'last_reviewed_at')::timestamptz is distinct from reviewed
       or target->>'review_state_id' is distinct from previous->>'review_state_id'
       or event->>'review_state_id' is distinct from previous->>'review_state_id'
       or (target->>'version')::integer is distinct from (previous->>'version')::integer + 1 then
      raise exception 'invalid_review_transition';
    end if;
    select * into r from v3.review_states where user_id = p_user_id and concept_id = p_concept_id
      and review_mode = 'concept_to_meaning' for update;
    if not found then
      if p_transition->>'create' is distinct from 'true' or (previous->>'version')::integer <> 0 then
        return jsonb_build_object('status', 'conflict');
      end if;
      insert into v3.review_states(id, user_id, concept_id, review_mode, fsrs_state, due_at, version)
        values ((previous->>'review_state_id')::uuid, p_user_id, p_concept_id, 'concept_to_meaning', 'new', reviewed, 0)
        on conflict (user_id, concept_id, review_mode) do nothing returning * into r;
      if not found then return jsonb_build_object('status', 'conflict'); end if;
    elsif p_transition->>'create' is distinct from 'false' then
      return jsonb_build_object('status', 'conflict');
    end if;
    if r.id is distinct from (previous->>'review_state_id')::uuid
       or r.version is distinct from (previous->>'version')::integer then
      return jsonb_build_object('status', 'conflict');
    end if;
    update v3.review_states set
      stability = (target->>'stability')::numeric, difficulty = (target->>'difficulty')::numeric,
      elapsed_days = (target->>'elapsed_days')::integer, scheduled_days = (target->>'scheduled_days')::integer,
      step = (target->>'step')::integer,
      reps = (target->>'reps')::integer, lapses = (target->>'lapses')::integer,
      fsrs_state = (target->>'fsrs_state')::v3.fsrs_state, due_at = (target->>'due_at')::timestamptz,
      last_reviewed_at = reviewed, version = r.version + 1, updated_at = now()
      where id = r.id;
    insert into v3.review_events(review_state_id, review_mode, rating, provenance,
        previous_scheduling_state, resulting_scheduling_state, reviewed_at)
      values (r.id, 'concept_to_meaning', (event->>'rating')::integer, 'review_answer',
              event->'previous_scheduling_state', event->'resulting_scheduling_state', reviewed);
    scheduled := true;
    next_due := (target->>'due_at')::timestamptz;
  else
    select rs.due_at into next_due from v3.review_states rs where rs.user_id = p_user_id
      and rs.concept_id = p_concept_id and rs.review_mode = 'concept_to_meaning';
  end if;

  insert into v3.learner_activity_log(user_id, language_code, client_event_id, kind, item_type, item_id, source_type,
                                      source_id, outcome, score, detail)
    values (p_user_id, lang, event_id, p_log->>'kind', 'concept', p_concept_id::text, 'review_deck', pass_id,
            p_log->>'outcome', (p_log->>'score')::numeric,
            coalesce(p_log->'detail', '{}'::jsonb)
              || jsonb_build_object('scheduled', scheduled, 'next_review_at', next_due));
  if p_log->>'outcome' = 'correct' then
    if p_log->>'kind' in ('choice', 'cloze') then
      insert into v3.target_events(user_id, concept_id, kind, outcome, event_key)
        values (p_user_id, p_concept_id,
                case p_log->>'kind' when 'choice' then 'recognition' else 'recall' end,
                'correct', 'usage:' || event_id);
      update v3.saved_concepts
         set rung = case p_log->>'kind' when 'choice' then 1 else 2 end, updated_at = now()
       where user_id = p_user_id and concept_id = p_concept_id
         and rung < case p_log->>'kind' when 'choice' then 1 else 2 end;
    end if;
    update v3.learner_study_requests set status = 'done', closed_at = now()
     where user_id = p_user_id and language_code = lang and item_type = 'concept'
       and item_id = p_concept_id::text and status = 'open'
       and kind = case p_log->>'kind' when 'pronunciation' then 'pronunciation_retry' else 'word_review' end;
    get diagnostics closed = row_count;
  end if;
  return jsonb_build_object('status', case when scheduled then 'applied' else 'graded' end,
                            'next_review_at', next_due, 'requests_closed', closed);
end $function$;

create or replace function v3.commit_speaking_review(p_session_id uuid, p_user_id uuid, p_concept_id uuid, p_transition jsonb)
 returns text
 language plpgsql
 set search_path to ''
as $function$
declare
  s v3.speaking_sessions%rowtype;
  r v3.review_states%rowtype;
  stored jsonb;
  used_at timestamptz;
  previous jsonb := p_transition->'previous';
  target jsonb := p_transition->'next';
  event jsonb := p_transition->'event';
  eligible boolean;
  review_result text := 'skipped';
begin
  select * into s from v3.speaking_sessions where id = p_session_id and user_id = p_user_id for update;
  if not found or s.status not in ('projecting', 'completed') then return 'skipped'; end if;
  select value into stored from jsonb_array_elements(s.events) where value->>'concept_id' = p_concept_id::text;
  if not found or stored->>'kind' <> 'spontaneous_use' then return 'skipped'; end if;
  if stored ? 'review_status' then return 'duplicate'; end if;
  select occurred_at into used_at from v3.target_events
    where user_id = s.user_id and concept_id = p_concept_id
      and event_key = 'l2:' || s.id::text || ':' || p_concept_id::text
      and kind = 'spontaneous_use' and outcome = 'correct';
  if not found then return 'skipped'; end if;
  perform 1 from v3.saved_concepts sc where sc.user_id = s.user_id and sc.concept_id = p_concept_id
    and sc.status in ('active', 'backlog') for update;
  eligible := found;
  if eligible and p_transition is not null then
    if (previous->>'user_id')::uuid is distinct from s.user_id
       or (target->>'user_id')::uuid is distinct from s.user_id
       or (previous->>'concept_id')::uuid is distinct from p_concept_id
       or (target->>'concept_id')::uuid is distinct from p_concept_id
       or previous->>'review_mode' is distinct from 'concept_to_meaning'
       or target->>'review_mode' is distinct from 'concept_to_meaning'
       or event->>'review_mode' is distinct from 'concept_to_meaning'
       or (event->>'rating')::integer is distinct from 3
       or event->>'provenance' is distinct from 'speaking_use'
       or (event->>'attempt_id') is not null
       or (event->>'reviewed_at')::timestamptz is distinct from used_at
       or (target->>'last_reviewed_at')::timestamptz is distinct from used_at
       or (target->>'due_at')::timestamptz <= used_at
       or target->>'review_state_id' is distinct from previous->>'review_state_id'
       or event->>'review_state_id' is distinct from previous->>'review_state_id'
       or (target->>'version')::integer is distinct from (previous->>'version')::integer + 1
       or (target->>'reps')::integer is distinct from (previous->>'reps')::integer + 1
       or (target->>'lapses')::integer is distinct from (previous->>'lapses')::integer then
      raise exception 'invalid_speaking_review_transition';
    end if;
    select * into r from v3.review_states where user_id = s.user_id and concept_id = p_concept_id
      and review_mode = 'concept_to_meaning' for update;
    if not found then
      if p_transition->>'create' is distinct from 'true' or (previous->>'version')::integer <> 0
         or previous->>'fsrs_state' is distinct from 'new' or (previous->>'reps')::integer <> 0
         or (previous->>'lapses')::integer <> 0 or previous->>'last_reviewed_at' is not null then
        return 'conflict';
      end if;
      insert into v3.review_states(id, user_id, concept_id, review_mode, fsrs_state, due_at, version)
        values ((previous->>'review_state_id')::uuid, s.user_id, p_concept_id, 'concept_to_meaning', 'new', used_at, 0)
        on conflict (user_id, concept_id, review_mode) do nothing returning * into r;
      if not found then return 'conflict'; end if;
    elsif p_transition->>'create' is distinct from 'false' then
      return 'conflict';
    end if;
    if r.last_reviewed_at is null or r.last_reviewed_at < used_at then
      if r.id is distinct from (previous->>'review_state_id')::uuid
         or r.version is distinct from (previous->>'version')::integer then return 'conflict'; end if;
      update v3.review_states set
        stability = (target->>'stability')::numeric, difficulty = (target->>'difficulty')::numeric,
        elapsed_days = (target->>'elapsed_days')::integer, scheduled_days = (target->>'scheduled_days')::integer,
        step = (target->>'step')::integer,
        reps = (target->>'reps')::integer, lapses = (target->>'lapses')::integer,
        fsrs_state = (target->>'fsrs_state')::v3.fsrs_state, due_at = (target->>'due_at')::timestamptz,
        last_reviewed_at = used_at, version = r.version + 1, updated_at = now()
        where id = r.id;
      insert into v3.review_events(review_state_id, review_mode, rating, provenance,
          previous_scheduling_state, resulting_scheduling_state, reviewed_at)
        values (r.id, 'concept_to_meaning', 3, 'speaking_use',
                event->'previous_scheduling_state', event->'resulting_scheduling_state', used_at);
      review_result := 'applied';
    end if;
  end if;
  update v3.speaking_sessions set events = (
    select jsonb_agg(case when value->>'concept_id' = p_concept_id::text
      then value || jsonb_build_object('review_status', review_result) else value end order by position)
    from jsonb_array_elements(s.events) with ordinality as items(value, position)) where id = s.id;
  return review_result;
end;
$function$;
