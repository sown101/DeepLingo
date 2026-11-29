-- Historical agent reasons and ASR word labels cannot be linked to verified source text.
-- Preserve the request, the numeric scores and their timestamps.
update v3.learner_study_requests
   set reason = null
 where created_by = 'agent' and reason is not null;

update v3.learner_pronunciation_scores
   set weak_words = '[]'::jsonb
 where weak_words <> '[]'::jsonb;

-- An older worker may still submit its reason while the new release is rolling out.
create function v3.clear_agent_request_reason()
returns trigger language plpgsql security invoker set search_path = '' as $$
begin
  new.reason := null;
  return new;
end $$;

revoke all on function v3.clear_agent_request_reason() from public, anon, authenticated;

create trigger clear_agent_request_reason
before insert or update of created_by, reason on v3.learner_study_requests
for each row when (new.created_by = 'agent' and new.reason is not null)
execute function v3.clear_agent_request_reason();
