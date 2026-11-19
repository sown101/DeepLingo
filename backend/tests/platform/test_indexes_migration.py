"""Static checks: the index migration drops only indexes that a unique constraint of the same table already covers."""
import re
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
# dropped index -> (migration that created it, migration that holds the covering unique constraint, its text)
COVERED = {
    "channels_source_external_idx": ("028_indexes.sql", "006_channels.sql", "unique (source, external_channel_id)"),
    "companion_proposals_plan_idx": ("20261017090000_companion_study_plan_adr021.sql",
                                     "20261017090000_companion_study_plan_adr021.sql", "unique (plan_id, position)"),
    "concepts_lookup_idx": ("028_indexes.sql", "20260924023458_v5l4_concept_sense_identity.sql",
                            "unique (language_code, type, normalized_text, sense_key)"),
    "dictionary_entries_lookup_idx": ("028_indexes.sql", "013_dictionary_entries.sql",
                                      "unique (language_code, normalized_headword, part_of_speech)"),
    "review_states_concept_mode_idx": ("028_indexes.sql", "023_review_states.sql",
                                       "unique (user_id, concept_id, review_mode)"),
    "video_transcripts_video_language_idx": ("028_indexes.sql", "008_video_transcripts.sql",
                                             "unique (video_id, language_code, source)"),
    "word_group_import_rows_group_idx": ("20261026100000_word_lists_l1b.sql", "20261026100000_word_lists_l1b.sql",
                                         "unique (group_id, position)"),
}


def _sql(name: str) -> str:
    lines = (MIGRATIONS / name).read_text(encoding="utf-8").casefold().splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("--"))


def test_it_drops_exactly_the_indexes_a_unique_constraint_covers() -> None:
    dropped = set(re.findall(r"drop index if exists v3\.(\w+);", _sql("20261119110000_indexes.sql")))
    assert dropped == set(COVERED)
    for name, (index_file, constraint_file, constraint) in COVERED.items():
        assert name in _sql(index_file), name
        assert constraint in _sql(constraint_file), name


def test_it_adds_the_missing_indexes_and_never_cascades_or_drops_tables() -> None:
    sql = _sql("20261119110000_indexes.sql")
    for index in ("learner_pronunciation_scores_occurred_idx", "video_work_intents_video_idx",
                  "video_work_intents_region_preparation_idx"):
        assert f"create index if not exists {index}" in sql
    assert "cascade" not in sql and "drop table" not in sql
    assert "review_events_attempt_idx" not in sql
