-- Preserve legacy reviews by learner before retiring attempt IDs and old scheduling modes.
create table if not exists v3.review_history_archive (
  user_id uuid not null references v3.profiles(id) on delete cascade,
  entity text not null check (entity in ('review_state', 'review_event')),
  original_id uuid not null,
  snapshot jsonb not null check (jsonb_typeof(snapshot) = 'object'),
  archived_at timestamptz not null default now(),
  primary key (user_id, entity, original_id)
);
alter table v3.review_history_archive enable row level security;
revoke all on v3.review_history_archive from public, anon, authenticated;
grant select on v3.review_history_archive to service_role;

do $archive$
begin
  lock table v3.review_states, v3.review_events in access exclusive mode;

  insert into v3.review_history_archive(user_id, entity, original_id, snapshot)
  select r.user_id, 'review_state', r.id, to_jsonb(r)
  from v3.review_states r
  where r.review_mode <> 'concept_to_meaning'
  on conflict do nothing;

  insert into v3.review_history_archive(user_id, entity, original_id, snapshot)
  select r.user_id, 'review_event', e.id, to_jsonb(e)
  from v3.review_events e join v3.review_states r on r.id = e.review_state_id
  where to_jsonb(e)->>'attempt_id' is not null
     or e.review_mode <> 'concept_to_meaning' or r.review_mode <> 'concept_to_meaning'
  on conflict do nothing;

  delete from v3.review_events where review_mode <> 'concept_to_meaning';
  delete from v3.review_states where review_mode <> 'concept_to_meaning';

  alter table v3.review_events drop column if exists attempt_id;
  if not exists (select 1 from pg_constraint where conname = 'review_events_active_mode_check'
                 and conrelid = 'v3.review_events'::regclass) then
    alter table v3.review_events
      add constraint review_events_active_mode_check check (review_mode = 'concept_to_meaning');
  end if;
  if not exists (select 1 from pg_constraint where conname = 'review_states_active_mode_check'
                 and conrelid = 'v3.review_states'::regclass) then
    alter table v3.review_states
      add constraint review_states_active_mode_check check (review_mode = 'concept_to_meaning');
  end if;
end $archive$;
