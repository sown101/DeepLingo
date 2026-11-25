-- Keep list memberships and imported rows within one learner, including service-role writes.
alter table v3.word_groups add constraint word_groups_id_user_unique unique (id, user_id);
alter table v3.saved_concepts add constraint saved_concepts_id_user_unique unique (id, user_id);

alter table v3.word_group_items add column user_id uuid;
update v3.word_group_items item set user_id = owner.user_id
  from v3.word_groups owner where owner.id = item.group_id;
alter table v3.word_group_items
  alter column user_id set not null,
  add constraint word_group_item_own_group_fk foreign key (group_id, user_id)
    references v3.word_groups(id, user_id) on delete cascade,
  add constraint word_group_item_own_word_fk foreign key (saved_concept_id, user_id)
    references v3.saved_concepts(id, user_id) on delete cascade;

create function v3.set_word_group_item_owner()
returns trigger language plpgsql security invoker set search_path = '' as $$
begin
  select g.user_id into new.user_id from v3.word_groups g where id = new.group_id;
  return new;
end
$$;

create trigger set_word_group_item_owner before insert or update of group_id
  on v3.word_group_items for each row execute function v3.set_word_group_item_owner();

revoke all on function v3.set_word_group_item_owner() from public, anon, authenticated;
grant execute on function v3.set_word_group_item_owner() to service_role;

alter table v3.word_group_items
  drop constraint word_group_items_group_id_fkey,
  drop constraint word_group_items_saved_concept_id_fkey;
alter table v3.word_group_import_rows
  add constraint word_group_import_own_group_fk foreign key (group_id, user_id)
    references v3.word_groups(id, user_id) on delete cascade,
  drop constraint word_group_import_rows_group_id_fkey;
