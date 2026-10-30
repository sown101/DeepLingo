import json
from pathlib import Path

from app.modules.content.domain.grammar_bank import GrammarBank


class GrammarBanks:
    def __init__(self, root: Path | None = None):
        self.root = root or Path(__file__).resolve().parents[4] / "content/grammar_review"

    def for_language(self, language: str, support: str) -> list[GrammarBank]:
        files = {"en": "en/a1.json", "zh": "zh/hsk1.json"}
        if language not in files:
            return []
        bank = GrammarBank.model_validate(json.loads((self.root / files[language]).read_text(encoding="utf-8")))
        if bank.language != language or bank.support_language != support or bank.approval is None:
            return []
        bank.require_approval()
        return [bank]
