-- A learner can pick a different picture without changing the shared default.
create table v3.learner_concept_images (
  like v3.concept_images including defaults including constraints,
  user_id uuid not null references v3.profiles(id) on delete cascade,
  primary key (user_id, concept_id),
  foreign key (concept_id) references v3.concepts(id) on delete cascade
);
create index learner_concept_images_concept_idx on v3.learner_concept_images(concept_id);
alter table v3.learner_concept_images enable row level security;
revoke all on v3.learner_concept_images from public, anon, authenticated;
grant select, insert, update on v3.learner_concept_images to service_role;
