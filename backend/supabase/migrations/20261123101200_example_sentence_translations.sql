-- Keep one source sentence and one translation per support language.
create table v3.example_sentence_translations (
  example_sentence_id uuid not null references v3.example_sentences(id) on delete cascade,
  language_code text not null references v3.languages(code) on delete restrict,
  text text not null check (char_length(text) between 1 and 300),
  primary key (example_sentence_id, language_code)
);

insert into v3.example_sentence_translations(example_sentence_id, language_code, text)
  select id, translation_language_code, translation from v3.example_sentences
  where translation is not null and translation_language_code is not null;

alter table v3.example_sentence_translations enable row level security;
revoke all on v3.example_sentence_translations from public, anon, authenticated;
grant select, insert on v3.example_sentence_translations to service_role;
