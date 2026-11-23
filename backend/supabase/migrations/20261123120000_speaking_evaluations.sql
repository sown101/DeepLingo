-- Owner decision 2026-11-23: evaluate each speaking session with the agent by six criteria (1-5) and keep the result
-- to show progress over time. Scores, short comments and the model's name only; no audio and no learner sentence.
-- Backend-only; rows cascade with the account and expire after 12 months like the pronunciation scores.
-- Forward-only. Applying it to any environment needs the owner's approval for that environment.

create table if not exists v3.speaking_evaluations (
  session_id uuid primary key,
  user_id uuid not null references v3.profiles(id) on delete cascade,
  language_code text not null references v3.languages(code) on delete restrict,
  channel text not null check (channel in ('voice', 'text')),
  status text not null default 'pending' check (status in ('pending', 'completed', 'failed')),
  criteria jsonb check (criteria is null or jsonb_typeof(criteria) = 'object'),
  summary text check (char_length(summary) <= 400),
  next_step text check (char_length(next_step) <= 300),
  model text check (char_length(model) <= 120),
  error_code text check (char_length(error_code) <= 40),
  occurred_at timestamptz not null default now(),
  completed_at timestamptz
);
create index if not exists speaking_evaluations_user_idx
  on v3.speaking_evaluations (user_id, language_code, occurred_at);

alter table v3.speaking_evaluations enable row level security;
revoke all privileges on v3.speaking_evaluations from public, anon, authenticated;
grant all privileges on v3.speaking_evaluations to service_role;

create or replace function v3.purge_expired_learner_data(p_limit integer default 1000)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare transcripts integer; scores integer; evaluations integer;
begin
  if p_limit is null or p_limit < 1 or p_limit > 10000 then
    raise exception 'Invalid purge limit' using errcode = '22023';
  end if;
  delete from v3.learner_speech_transcripts where id in (
    select id from v3.learner_speech_transcripts where occurred_at <= now() - interval '12 months' limit p_limit);
  get diagnostics transcripts = row_count;
  delete from v3.learner_pronunciation_scores where id in (
    select id from v3.learner_pronunciation_scores where occurred_at <= now() - interval '12 months' limit p_limit);
  get diagnostics scores = row_count;
  delete from v3.speaking_evaluations where session_id in (
    select session_id from v3.speaking_evaluations where occurred_at <= now() - interval '12 months' limit p_limit);
  get diagnostics evaluations = row_count;
  return jsonb_build_object('speech_transcripts', transcripts, 'pronunciation_scores', scores,
                            'speaking_evaluations', evaluations);
end $$;

revoke all on function v3.purge_expired_learner_data(integer) from public, anon, authenticated;
grant execute on function v3.purge_expired_learner_data(integer) to service_role;
