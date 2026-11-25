-- Consolidated notes require currently consented evidence owned by the learner.
create or replace function v3.add_agent_memory_with_evidence(p_user_id uuid, p_kind text, p_text text,
                                                             p_language_code text, p_max_rows integer,
                                                             p_evidence jsonb, p_source text)
returns uuid
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_id uuid;
  reference jsonb;
begin
  if p_source = 'consolidated' then
    perform 1 from v3.learner_agent_consent
      where user_id = p_user_id and voice_consent and transcript_consent for share;
    if not found then return null; end if;
    if jsonb_typeof(p_evidence) is distinct from 'array' then return null; end if;
    if jsonb_array_length(p_evidence) not between 1 and 3 then return null; end if;
    for reference in
      select value from jsonb_array_elements(p_evidence) order by value->>'session_id', value->>'turn_index'
    loop
      perform 1 from v3.learner_speech_transcripts
        where user_id = p_user_id and session_id = (reference->>'session_id')::uuid
          and turn_index = (reference->>'turn_index')::integer
          and occurred_at > now() - interval '12 months' for share;
      if not found then return null; end if;
    end loop;
  end if;
  perform pg_advisory_xact_lock(hashtextextended('learner_agent_memory:' || p_user_id::text, 0));
  insert into v3.learner_agent_memory (user_id, kind, text, language_code, created_at, evidence, source)
  values (p_user_id, p_kind, p_text, p_language_code, clock_timestamp(), coalesce(p_evidence, '[]'::jsonb), p_source)
  returning id into v_id;
  delete from v3.learner_agent_memory m
   where m.user_id = p_user_id
     and m.id in (select r.id from v3.learner_agent_memory r
                   where r.user_id = p_user_id
                   order by r.created_at desc, r.id desc
                   offset greatest(p_max_rows, 1));
  return v_id;
end;
$$;
