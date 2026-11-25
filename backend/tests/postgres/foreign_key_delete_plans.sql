
begin;
create temporary table audit_activity (like v3.learner_activity_log including defaults including indexes);
create temporary table audit_workspaces (like v3.learner_video_workspaces including defaults including indexes);
create temporary table audit_proposals (like v3.companion_proposals including defaults including indexes);
create temporary table audit_work (like v3.video_work_intents including defaults including indexes);

insert into audit_activity(user_id, language_code, client_event_id, kind, outcome)
select md5('owner' || i % 1000)::uuid, 'en', 'fixture:' || i, 'video_watched', 'done'
  from generate_series(1, 60000) i;
insert into audit_workspaces(library_item_id, user_id, updated_at)
select md5('item' || i)::uuid, md5('owner' || i % 1000)::uuid, now()
  from generate_series(1, 20000) i;
insert into audit_proposals(plan_id, user_id, library_item_id, position, kind, minutes, reason)
select md5('plan' || i)::uuid, md5('owner' || i % 1000)::uuid, md5('item' || i % 20000)::uuid,
       0, 'video_practice', 5, 'fixture'
  from generate_series(1, 60000) i;
insert into audit_work(video_id, region_preparation_id, stage, generation, state, completed_at)
select md5('video' || i % 20000)::uuid, md5('region' || i % 20000)::uuid,
       'region_preparation', 1 + i / 20000, 'completed', now()
  from generate_series(1, 60000) i;

analyze audit_activity;
analyze audit_workspaces;
analyze audit_proposals;
analyze audit_work;

do $$
declare
  label text;
  command text;
  plan jsonb;
begin
  for label, command in values
    ('account activity', 'delete from audit_activity where user_id = md5(''owner100'')::uuid'),
    ('library workspace (composite FK)', 'delete from audit_workspaces where library_item_id = md5(''item100'')::uuid
                                          and user_id = md5(''owner100'')::uuid'),
    ('library proposals (partial index)', 'delete from audit_proposals where library_item_id = md5(''item100'')::uuid'),
    ('video work', 'delete from audit_work where video_id = md5(''video100'')::uuid'),
    ('region work (partial index)', 'delete from audit_work where region_preparation_id = md5(''region101'')::uuid')
  loop
    execute 'explain (analyze, buffers, format json) ' || command into plan;
    if plan::text not like '%Index%' or plan::text like '%Seq Scan%' then
      raise exception 'Expected indexed child deletion for %', label;
    end if;
    raise notice '% uses %', label, (plan->0->'Plan'->'Plans'->0->>'Node Type');
  end loop;
end $$;
rollback;
