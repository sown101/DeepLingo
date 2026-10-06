-- READ-ONLY. Intended target after owner authorization: development sqlcckgdfxyrepqawahn only.
-- Verify the connection's project in the tool/URL independently; database names are not project proof.
select version, name from supabase_migrations.schema_migrations
where name like '%v6b2d%' or name like '%v6b2c%' order by version;

select column_name, data_type, is_nullable, column_default
from information_schema.columns
where table_schema = 'v3' and table_name = 'session_activities'
order by ordinal_position;

select conname, contype, pg_get_constraintdef(oid) as definition
from pg_constraint where conrelid in (
  'v3.session_activities'::regclass, 'v3.learning_sessions'::regclass,
  'v3.review_materializations'::regclass, 'v3.attempts'::regclass,
  'v3.assessments'::regclass, 'v3.assessment_applications'::regclass
) order by conrelid, conname;

select count(*) as activity_count,
       count(*) filter (where prompt_payload = '{}'::jsonb and expected_response_payload is null) as missing,
       count(*) filter (where prompt_payload = '{}'::jsonb and expected_response_payload is not null) as partial,
       md5(coalesce(string_agg(id::text || ':' || prompt_payload::text || ':' ||
           coalesce(expected_response_payload::text, 'SQL_NULL'), '|' order by id), '')) as historical_payload_fingerprint
from v3.session_activities;

select 'attempts' as relation, count(*) from v3.attempts
union all select 'assessments', count(*) from v3.assessments
union all select 'assessment_applications', count(*) from v3.assessment_applications
union all select 'review_states', count(*) from v3.review_states
union all select 'review_events', count(*) from v3.review_events;

-- Repeat after apply and before creating fixtures; historical fingerprint/counts must match.
select p.proname, p.prosecdef, p.proconfig, p.proacl,
       pg_get_function_identity_arguments(p.oid) as arguments,
       has_function_privilege('anon', p.oid, 'EXECUTE') as anon_execute,
       has_function_privilege('authenticated', p.oid, 'EXECUTE') as authenticated_execute,
       has_function_privilege('service_role', p.oid, 'EXECUTE') as service_execute
from pg_proc p join pg_namespace n on n.oid = p.pronamespace
where n.nspname = 'v3' and p.proname in (
  'materialize_session_activity_if_absent', 'guard_materialized_activity_payload',
  'mark_review_materialization_failed'
);

select t.tgname, pg_get_triggerdef(t.oid) as definition
from pg_trigger t where t.tgrelid = 'v3.session_activities'::regclass and not t.tgisinternal;
select relname, relrowsecurity, relforcerowsecurity, relacl
from pg_class where oid in ('v3.session_activities'::regclass, 'v3.review_materializations'::regclass);
select policyname, roles, cmd, qual, with_check from pg_policies
where schemaname = 'v3' and tablename in ('session_activities', 'review_materializations');
