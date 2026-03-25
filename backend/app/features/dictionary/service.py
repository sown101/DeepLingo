"""
app/features/dictionary/service.py

Chiến lược tra từ:
  - zh, ja  → offline (CC-CEDICT / JMdict đã import vào vocabulary_master)
  - ko       → KRDict API (free, cần API key)
  - en/fr/de → Free Dictionary API + cache vào vocabulary_master
"""

import os, httpx
from app.features.dictionary.repository import DictionaryRepository
from app.features.dictionary.schemas import DictionaryEntry
import logging

logger = logging.getLogger(__name__)

KRDICT_KEY = os.getenv("KRDICT_API_KEY", "")

_FREE_DICT_LANGS = {"en", "fr", "de", "es", "it", "pt"}

class DictionaryService:

    def __init__(self):
        self.repo = DictionaryRepository()

    # ── Public entry point ────────────────────────────────────────────────

    async def lookup(self, word: str, language: str) -> DictionaryEntry | None:
        """
        Tra từ: thử cache trước, rồi mới gọi nguồn ngoài.
        Kết quả luôn được cache lại vào vocabulary_master.
        """
        word = word.strip()
        if not word:
            return None

        # 1. Kiểm tra cache trong vocabulary_master
        cached = await self._from_cache(word, language)
        if cached:
            return cached

        # 2. Fetch từ nguồn phù hợp
        entry = None
        if language in ("zh", "ja"):
            # Offline — nếu không có trong cache thì không có
            return None
        elif language == "ko":
            entry = await self._from_krdict(word)
        elif language in _FREE_DICT_LANGS:
            entry = await self._from_free_dict(word, language)

        # 3. Cache kết quả mới
        if entry:
            await self._save_to_cache(entry, language)

        return entry

    # ── Cache layer (vocabulary_master via repository) ───────────────────

    async def _from_cache(self, word: str, language: str) -> DictionaryEntry | None:
        row = self.repo.find(word, language)
        return self._row_to_entry(row) if row else None

    async def _save_to_cache(self, entry: DictionaryEntry, language: str):
        self.repo.save_cache({
            "word": entry.word, "language": language,
            "pronunciation": entry.pronunciation,
            "audio_url": entry.audio_url,
            "word_type": entry.word_type,
            "definitions": entry.definitions,
            "examples": entry.examples,
            "frequency_rank": entry.frequency_rank,
        })

    # ── Free Dictionary API (en/fr/de/...) ───────────────────────────────

    async def _from_free_dict(self, word: str, language: str) -> DictionaryEntry | None:
        url = f"https://api.dictionaryapi.dev/api/v2/entries/{language}/{word}"
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                r = await client.get(url)
            if r.status_code != 200:
                return None
            data = r.json()
            if not data or not isinstance(data, list):
                return None

            item = data[0]
            phonetics = item.get("phonetics", [])
            audio_url = next(
                (p.get("audio") for p in phonetics if p.get("audio")), None
            )
            pronunciation = next(
                (p.get("text") for p in phonetics if p.get("text")), None
            )

            definitions = {}
            examples = {}
            synonyms = []
            antonyms = []

            for meaning in item.get("meanings", []):
                pos = meaning.get("partOfSpeech", "other")
                defs = []
                exs  = []
                for d in meaning.get("definitions", []):
                    if d.get("definition"):
                        defs.append(d["definition"])
                    if d.get("example"):
                        exs.append(d["example"])
                    synonyms.extend(d.get("synonyms", []))
                    antonyms.extend(d.get("antonyms", []))
                if defs:
                    definitions[pos] = defs[:3]   # tối đa 3 nghĩa/từ loại
                if exs:
                    examples[pos] = exs[:2]

            return DictionaryEntry(
                word=word,
                language=language,
                pronunciation=pronunciation,
                audio_url=audio_url,
                word_type=list(definitions.keys())[0] if definitions else None,
                definitions=definitions,
                examples=examples,
                synonyms=list(set(synonyms))[:8],
                antonyms=list(set(antonyms))[:8],
            )
        except Exception as e:
            logger.error(f"Free Dictionary API error for {word}: {e}")
            return None

    # ── KRDict API (ko) ──────────────────────────────────────────────────

    async def _from_krdict(self, word: str) -> DictionaryEntry | None:
        if not KRDICT_KEY:
            logger.warning("KRDICT_API_KEY not set")
            return None
        url = "https://krdict.korean.go.kr/api/search"
        params = {
            "key": KRDICT_KEY,
            "q": word,
            "translated": "y",
            "trans_lang": "1",   # 1 = English
            "type_search": "exact",
        }
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                r = await client.get(url, params=params)
            if r.status_code != 200:
                return None

            # KRDict trả XML — parse đơn giản
            import xml.etree.ElementTree as ET
            root = ET.fromstring(r.text)
            items = root.findall(".//item")
            if not items:
                return None

            item = items[0]
            definitions = {}
            examples = {}
            for sense in item.findall(".//sense"):
                pos = sense.findtext("pos") or "other"
                definition = sense.findtext("definition") or ""
                example = sense.findtext(".//example") or ""
                if definition:
                    definitions.setdefault(pos, []).append(definition)
                if example:
                    examples.setdefault(pos, []).append(example)

            return DictionaryEntry(
                word=word,
                language="ko",
                pronunciation=item.findtext("pronunciaton"),
                word_type=item.findtext("pos"),
                definitions=definitions,
                examples=examples,
                synonyms=[],
                antonyms=[],
            )
        except Exception as e:
            logger.error(f"KRDict API error for {word}: {e}")
            return None

    # ── Helper ────────────────────────────────────────────────────────────

    def _row_to_entry(self, row: dict) -> DictionaryEntry:
        return DictionaryEntry(
            word=row["word"],
            language=row["language"],
            pronunciation=row.get("pronunciation"),
            audio_url=row.get("audio_url"),
            word_type=row.get("word_type"),
            definitions=row.get("definitions") or {},
            examples=row.get("examples") or {},
            synonyms=row.get("definitions", {}).get("synonyms", []),
            antonyms=row.get("definitions", {}).get("antonyms", []),
            hsk_level=row.get("hsk_level"),
            jlpt_level=row.get("jlpt_level"),
            frequency_rank=row.get("frequency_rank"),
        )

    # ── Tìm từ xuất hiện trong video nào ────────────────────────────────

    async def get_video_appearances(
        self, word: str, language: str, limit: int = 5
    ) -> list[dict]:
        return self.repo.find_in_videos(word, language, limit)

    async def autocomplete(self, query: str, language: str) -> list[dict]:
        return self.repo.search_autocomplete(query, language)