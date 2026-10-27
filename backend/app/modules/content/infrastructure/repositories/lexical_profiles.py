"""Stored word profiles of transcripts (`video_lexical_profiles`, `video_lexemes`) and the segment texts they are built from (L1c).

Service-role only: the rows are derived server data. The profile row is written last, so a profile row
means its lexemes are complete; a rebuild replaces the lexemes first and then the profile row."""
from __future__ import annotations

from uuid import UUID

from app.modules.content.application.lexical_profile import Lexeme, StoredProfile
from app.platform.persistence import V3Repository

PAGE = 1000  # PostgREST returns at most this many rows per read
INSERT_CHUNK = 500
MAX_PAGES = 200


class LexemeRepository(V3Repository):
    table_name = "video_lexemes"

    def list_for_transcript(self, transcript_id: UUID) -> list[Lexeme]:
        rows: list[dict] = []
        for page in range(MAX_PAGES):
            chunk = (self.table().select("lexeme,level_label,matched,occurrences,level_derived")
                     .eq("transcript_id", str(transcript_id)).order("lexeme")
                     .range(page * PAGE, page * PAGE + PAGE - 1).execute().data or [])
            rows.extend(chunk)
            if len(chunk) < PAGE:
                break
        return [Lexeme(row["lexeme"], row.get("level_label"), bool(row["matched"]), int(row["occurrences"]),
                       bool(row.get("level_derived")))
                for row in rows]

    def replace(self, transcript_id: UUID, lexemes: list[Lexeme]) -> None:
        self.table().delete().eq("transcript_id", str(transcript_id)).execute()
        for start in range(0, len(lexemes), INSERT_CHUNK):
            self.table().insert([
                {"transcript_id": str(transcript_id), "lexeme": item.lexeme, "level_label": item.level,
                 "matched": item.matched, "occurrences": item.occurrences,
                 "level_derived": item.level_derived}
                for item in lexemes[start:start + INSERT_CHUNK]
            ]).execute()


class LexicalProfileRepository(V3Repository):
    table_name = "video_lexical_profiles"

    def __init__(self, client):
        super().__init__(client)
        self._lexemes = LexemeRepository(client)

    def get(self, transcript_id: UUID) -> StoredProfile | None:
        rows = (self.table().select("*").eq("transcript_id", str(transcript_id)).limit(1).execute().data or [])
        if not rows:
            return None
        row = rows[0]
        return StoredProfile(UUID(str(row["transcript_id"])), row["language_code"], int(row["profile_version"]),
                             int(row["token_count"]), int(row["proper_noun_count"]), int(row["speech_ms"]),
                             row.get("source_hash"))

    def lexemes(self, transcript_id: UUID) -> list[Lexeme]:
        return self._lexemes.list_for_transcript(transcript_id)

    def replace(self, profile: StoredProfile, lexemes: list[Lexeme]) -> None:
        self._lexemes.replace(profile.transcript_id, lexemes)
        self.table().upsert({
            "transcript_id": str(profile.transcript_id), "language_code": profile.language_code,
            "profile_version": profile.version, "token_count": profile.token_count,
            "proper_noun_count": profile.proper_noun_count, "speech_ms": profile.speech_ms,
            "source_hash": profile.source_hash,
        }, on_conflict="transcript_id").execute()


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
        return [(int(row["start_ms"]), int(row["end_ms"]), str(row["text"])) for row in rows]
