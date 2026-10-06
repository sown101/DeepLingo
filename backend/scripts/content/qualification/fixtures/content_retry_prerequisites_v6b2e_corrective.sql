-- ISOLATED PostgreSQL fixture ONLY. Minimal representative Content base tables.
-- Not a Supabase baseline and not authorized for any hosted project.
create role anon nologin;
create role authenticated nologin;
create role service_role nologin bypassrls;
create schema v3;
create schema extensions;
create function extensions.gen_random_uuid() returns uuid language sql
as 'select pg_catalog.gen_random_uuid()';
create type v3.processing_status as enum
 ('pending','processing','transcript_ready','learning_objects_ready','failed');
create table v3.videos (
 id uuid primary key default extensions.gen_random_uuid(),
 original_language_code text not null default 'en',
 processing_status v3.processing_status not null default 'pending',
 processing_error text, processing_error_code text,
 processing_retryable boolean not null default false,
 processing_started_at timestamptz, processing_completed_at timestamptz,
 learning_status text not null default 'not_started',
 learning_preparation_version text, learning_failure_code text,
 learning_retryable boolean not null default false,
 learning_started_at timestamptz, learning_completed_at timestamptz,
 updated_at timestamptz not null default now()
);
create table v3.learner_videos (
 id uuid primary key default extensions.gen_random_uuid(),
 user_id uuid not null, video_id uuid not null references v3.videos(id),
 created_at timestamptz not null default now(), updated_at timestamptz not null default now(),
 unique(user_id,video_id)
);
-- Actual 2D materialization function is compiled against this representative type;
-- it is not exercised or promoted to a Supabase/A09 qualification in this fixture.
create table v3.session_activities (
 id uuid primary key, session_id uuid, activity_type text, learning_object_id uuid,
 concept_id uuid, prompt_payload jsonb not null default '{}',
 expected_response_payload jsonb, status text, updated_at timestamptz
);
grant usage on schema v3, extensions to service_role;
grant usage on schema v3 to anon, authenticated;
grant select,insert,update,delete on v3.videos,v3.learner_videos to service_role;
