-- Older tracks retain their IDs, including rows already referenced by learner activities.
alter table v3.video_transcripts
  add column source_generation integer not null default 0 check (source_generation >= 0),
  add column is_current boolean not null default true,
  drop constraint video_transcripts_unique_track,
  add constraint video_transcripts_unique_version unique (video_id, language_code, source, source_generation);

create unique index video_transcripts_claim_generation_idx
  on v3.video_transcripts(video_id, source_generation)
  where is_original and source_generation > 0;

alter table v3.video_work_intents
  add column replace_transcript boolean not null default false
    check (not replace_transcript or stage = 'transcript');
