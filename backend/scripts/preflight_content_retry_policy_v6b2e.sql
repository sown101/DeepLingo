-- READ ONLY. Run only against the independently verified development project.
-- This file is not permission to mutate, drain queues, or apply the migration.
select version, name from supabase_migrations.schema_migrations
where name in ('durable_content_work_intents_v6b2b', 'content_worker_lease_fencing_v6b2c',
 'activity_materialization_cas_v6b2d', 'content_retry_policy_v6b2e',
 'content_retry_policy_v6b2e_corrective') order by version;

select column_name, data_type, is_nullable, column_default
from information_schema.columns where table_schema = 'v3' and table_name = 'video_work_intents'
order by ordinal_position;

select state, stage, count(*), max(claim_epoch), max(recovery_count)
from v3.video_work_intents group by state, stage;
select count(*) as running_intents from v3.video_work_intents where state = 'running';
select count(*) as active_intents from v3.video_work_intents
where state in ('pending', 'dispatched', 'running');
select processing_status, learning_status, count(*) from v3.videos
group by processing_status, learning_status;

select p.proname, pg_get_function_identity_arguments(p.oid), p.prosecdef, p.proconfig,
 p.proacl, md5(pg_get_functiondef(p.oid)) as definition_hash,
 has_function_privilege('anon', p.oid, 'execute') as anon_execute,
 has_function_privilege('authenticated', p.oid, 'execute') as authenticated_execute,
 has_function_privilege('service_role', p.oid, 'execute') as service_execute
from pg_proc p join pg_namespace n on n.oid = p.pronamespace
where n.nspname = 'v3' and p.proname in ('admit_video_content_work',
 'claim_leased_content_work', 'recover_expired_content_work', 'fail_claimed_content_work',
 'record_content_work_failure', 'complete_claimed_transcript', 'lock_current_content_claim');

select relname, relrowsecurity, relacl from pg_class c join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'v3' and relname in ('video_work_intents', 'session_activities');
select conname, pg_get_constraintdef(oid) from pg_constraint
where conrelid = 'v3.video_work_intents'::regclass;
select indexname, indexdef from pg_indexes where schemaname = 'v3' and tablename = 'video_work_intents';

select count(*) as historical_activities,
 md5(string_agg(id::text || prompt_payload::text || coalesce(expected_response_payload::text,'SQL_NULL'),
 '|' order by id)) as payload_fingerprint from v3.session_activities;
