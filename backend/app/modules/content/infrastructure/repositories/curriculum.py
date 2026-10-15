from typing import Any

from app.platform.persistence import V3Repository


class CurriculumRepository(V3Repository):
    """Curriculum levels (ADR-019); a level is replaced only through the atomic load RPC."""

    table_name = "curriculum_levels"

    def content_hash(self, *, language_code: str, framework: str, level: str) -> str | None:
        result = (
            self.table()
            .select("content_hash")
            .eq("language_code", language_code)
            .eq("framework", framework)
            .eq("level", level)
            .limit(1)
            .execute()
        )
        rows = result.data or []
        return rows[0]["content_hash"] if rows else None

    def load_level(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.client.schema(self.schema).rpc("load_curriculum_level", {"p_level": payload}).execute().data
