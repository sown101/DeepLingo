-- Keep the original save, any pause and the usage rung when an existing word is saved again.
create function v3.save_learner_concept(
    p_user_id uuid, p_concept_id uuid, p_save_source text, p_source_learning_object_id uuid,
    p_language_code text, p_level_label text, p_priority integer, p_explicit boolean
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  word_language text;
  saved v3.saved_concepts%rowtype;
begin
  select language_code into word_language from v3.concepts where id = p_concept_id;
  if not found or (p_language_code is not null and p_language_code <> word_language) then
    raise exception 'Word is unavailable in this language' using errcode = '22023';
  end if;

  insert into v3.saved_concepts as current_word(
      user_id, concept_id, save_source, source_learning_object_id, language_code,
      level_label, priority, explicit, status, activated_at, updated_at)
  values (p_user_id, p_concept_id, p_save_source, p_source_learning_object_id, word_language,
          p_level_label, p_priority, p_explicit, 'active', now(), now())
  on conflict (user_id, concept_id) do update
    set priority = greatest(current_word.priority, excluded.priority),
        explicit = current_word.explicit or excluded.explicit
  where current_word.priority < excluded.priority or (excluded.explicit and not current_word.explicit)
  returning * into saved;

  if not found then
    select * into saved from v3.saved_concepts where user_id = p_user_id and concept_id = p_concept_id;
  end if;
  return to_jsonb(saved);
end $$;

revoke all on function v3.save_learner_concept(uuid, uuid, text, uuid, text, text, integer, boolean)
  from public, anon, authenticated;
grant execute on function v3.save_learner_concept(uuid, uuid, text, uuid, text, text, integer, boolean)
  to service_role;
