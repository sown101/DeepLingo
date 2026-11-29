-- Every intentional save enters review immediately. Preserve existing word-use evidence.
update v3.saved_concepts
   set status = 'active', activated_at = coalesce(activated_at, created_at)
 where status = 'backlog';

alter table v3.saved_concepts
  alter column status set default 'active',
  alter column activated_at set default now(),
  drop constraint saved_concepts_status_check,
  add constraint saved_concepts_status_check check (status in ('active', 'suspended'));

comment on column v3.saved_concepts.status is 'Whether a saved word is active for review or paused by the learner.';

alter table v3.user_language_preferences drop column daily_new_limit;

create or replace function v3.upsert_language_profile(
  p_user_id uuid, p_learning_language text, p_support_language text, p_extra jsonb
) returns setof v3.user_language_preferences
language plpgsql security invoker set search_path = '' as $$
begin
  perform pg_advisory_xact_lock(hashtextextended('language_profile:' || p_user_id::text, 0));

  update v3.user_language_preferences
     set is_primary = false, updated_at = now()
   where user_id = p_user_id and is_primary and language_code <> p_learning_language;

  return query insert into v3.user_language_preferences as preference (
    user_id, language_code, support_language_code, is_primary, declared_level
  ) values (
    p_user_id, p_learning_language, p_support_language, true,
    p_extra->>'declared_level'
  ) on conflict (user_id, language_code) do update set
    support_language_code = excluded.support_language_code,
    is_primary = true,
    declared_level = case when p_extra ? 'declared_level' then excluded.declared_level else preference.declared_level end,
    updated_at = now()
  returning preference.*;
end;
$$;

revoke all on function v3.upsert_language_profile(uuid, text, text, jsonb) from public, anon, authenticated;
grant execute on function v3.upsert_language_profile(uuid, text, text, jsonb) to service_role;
