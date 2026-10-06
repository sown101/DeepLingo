"""Ports the content module consumes (ADR-015)."""
from typing import Protocol

from app.domain.models.v3 import Language


class LanguageCatalogReader(Protocol):
    def list_active(self) -> list[Language]: ...
