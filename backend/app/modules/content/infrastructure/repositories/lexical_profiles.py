"""Stored word profiles of transcripts (`video_lexical_profiles`, `video_lexemes`) and the segment texts they are built from (L1c).

Service-role only. A stored profile and its lexemes are read and replaced in one transaction."""
from __future__ import annotations

from collections import defaultdict
from uuid import UUID

from app.modules.content.application.lexical_profile import Lexeme, LexicalProfile, StoredProfile
from app.platform.persistence import IN_CHUNK, V3Repository, fetch_pages

PAGE = 1000  # PostgREST returns at most this many rows per read
MAX_PAGES = 200


def _transcript_rows(table, transcript_ids: list[UUID], columns: str, order: str) -> dict[UUID, list[dict]]:
    grouped = defaultdict(list)
    ids = list(dict.fromkeys(map(str, transcript_ids)))
    for start in range(0, len(ids), IN_CHUNK):
        chunk = ids[start:start + IN_CHUNK]
        query = (table().select(f"transcript_id,{columns}").in_("transcript_id", chunk)
                 .order("transcript_id").order(order))
        limit = MAX_PAGES * PAGE * len(chunk)
        rows = fetch_pages(query, limit + 1)
        if len(rows) > limit:
            raise ValueError("Too many transcript rows to read in one batch")
        for row in rows:
            grouped[UUID(row["transcript_id"])].append(row)
    return grouped


def _lexemes(rows: list[dict]) -> list[Lexeme]:
    return [Lexeme(row["lexeme"], row.get("level_label"), bool(row["matched"]), int(row["occurrences"]),
                   bool(row.get("level_derived"))) for row in rows]


def _stored_profile(row: dict) -> StoredProfile:
    return StoredProfile(UUID(str(row["transcript_id"])), row["language_code"], int(row["profile_version"]),
                         int(row["token_count"]), int(row["proper_noun_count"]), int(row["speech_ms"]),
                         row.get("source_hash"), row.get("dictionary_revision"))


def _spans(rows: list[dict]) -> list[tuple[int, int, str]]:
    return [(int(row["start_ms"]), int(row["end_ms"]), str(row["text"])) for row in rows]


class LexicalProfileRepository(V3Repository):
    table_name = "video_lexical_profiles"

    def snapshots(self, transcript_ids: list[UUID]) -> dict[UUID, LexicalProfile]:
        if not transcript_ids:
            return {}
        rows = self.client.schema(self.schema).rpc("read_lexical_profiles", {
            "p_transcript_ids": [str(key) for key in transcript_ids],
        }).execute().data or []
        snapshots = {}
        for row in rows:
            data = row["profile"]
            if data.get("dictionary_revision") != data.get("current_dictionary_revision"):
                continue
            profile = _stored_profile(data)
            snapshots[profile.transcript_id] = LexicalProfile(profile, _lexemes(row["lexemes"]))
        return snapshots

    def dictionary_revision(self, language: str) -> str | None:
        rows = (self.client.schema(self.schema).table("dictionary_revisions").select("revision")
                .eq("language_code", language).limit(1).execute().data or [])
        return rows[0]["revision"] if rows else None

    def replace(self, profile: StoredProfile, lexemes: list[Lexeme]) -> bool:
        result = self.client.schema(self.schema).rpc("publish_lexical_profile", {
            "p_profile": {
                "transcript_id": str(profile.transcript_id), "language_code": profile.language_code,
                "profile_version": profile.version, "token_count": profile.token_count,
                "proper_noun_count": profile.proper_noun_count, "speech_ms": profile.speech_ms,
                "source_hash": profile.source_hash,
                **({"dictionary_revision": profile.dictionary_revision} if profile.dictionary_revision is not None else {}),
            },
            "p_lexemes": [
                {"lexeme": item.lexeme, "level_label": item.level, "matched": item.matched,
                 "occurrences": item.occurrences, "level_derived": item.level_derived}
                for item in lexemes
            ],
        }).execute()
        return result.data is True


class SegmentTextRepository(V3Repository):
    """Every segment of a transcript, read in pages (a long video has more than one page of rows)."""

    table_name = "transcript_segments"

    def spans_and_texts(self, transcript_id: UUID) -> list[tuple[int, int, str]]:
        rows: list[dict] = []
        for page in range(MAX_PAGES):
            chunk = (self.table().select("sequence_number,start_ms,end_ms,text")
                     .eq("transcript_id", str(transcript_id)).order("sequence_number")
                     .range(page * PAGE, page * PAGE + PAGE - 1).execute().data or [])
            rows.extend(chunk)
            if len(chunk) < PAGE:
                break
        return _spans(rows)

    def spans_and_texts_for_many(self, transcript_ids: list[UUID]) -> dict[UUID, list[tuple[int, int, str]]]:
        grouped = _transcript_rows(self.table, transcript_ids, "start_ms,end_ms,text", "sequence_number")
        return {key: _spans(rows) for key, rows in grouped.items()}
