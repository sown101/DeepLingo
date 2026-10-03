"""
grammar_analyzer.py  –  Core AI analysis service

Nguyên tắc:
  - source_language: ngôn ngữ của text cần phân tích.
  - user_language:   ngôn ngữ để giải thích / dịch nghĩa cho user.
  - difficulty_level theo đúng framework của source_language:
      en → CEFR (A1..C2)   zh → HSK (HSK1..HSK6)
      ja → JLPT (N5..N1)   ko → TOPIK (TOPIK1..TOPIK6)
    → Phải khớp với DB CHECK constraint trong bảng subtitles.
  - Phiên âm chỉ cho zh/ja/ko (khớp với DB get_romanization() function).
  - translate_batch(): chỉ dịch, KHÔNG phân tích (dùng khi import).
  - analyze_sentence(): phân tích đầy đủ (dùng on-demand).
  - analyze_batch(): phân tích batch (dùng prewarm).
"""

from typing import List, Dict, Optional
from openai import OpenAI
from app.core.config import settings
import json
import logging
import functools

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────────────────────
# Language metadata (module-level, export để dùng ở các file khác)
# ──────────────────────────────────────────────────────────────────────────────

LANGUAGE_NAMES: dict[str, str] = {
    "en": "English",
    "vi": "Vietnamese",
    "zh": "Chinese (Simplified)",
    "ja": "Japanese",
    "ko": "Korean",
    "th": "Thai",
    "ar": "Arabic",
    "hi": "Hindi",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "pt": "Portuguese",
    "ru": "Russian",
    "id": "Indonesian",
    "ms": "Malay",
    "tr": "Turkish",
}

# Phải khớp với DB CHECK constraint trên cột difficulty_level
DIFFICULTY_FRAMEWORKS: dict[str, dict] = {
    "en": {"name": "CEFR",  "levels": ["A1", "A2", "B1", "B2", "C1", "C2"]},
    "zh": {"name": "HSK",   "levels": ["HSK1", "HSK2", "HSK3", "HSK4", "HSK5", "HSK6"]},
    "ja": {"name": "JLPT",  "levels": ["N5", "N4", "N3", "N2", "N1"]},
    "ko": {"name": "TOPIK", "levels": ["TOPIK1", "TOPIK2", "TOPIK3", "TOPIK4", "TOPIK5", "TOPIK6"]},
    # Ngôn ngữ khác dùng CEFR (phổ biến, hợp lệ theo DB constraint)
}

# Phải khớp với DB function get_romanization(lang): chỉ zh/ja/ko
"""ROMANIZATION_SYSTEMS: dict[str, str] = {
    "zh": "pinyin",
    "ja": "romaji",
    "ko": "hangul-roman",
}"""

@functools.lru_cache(maxsize=None)
def _load_romanization_from_db() -> dict[str, str]:
    """
    Đọc romanization config từ language_config table.
    Cache vĩnh viễn trong process (thay đổi rất hiếm).
    """
    try:
        from app.db.supabase import supabase
        rows = (
            supabase.table("language_config")
            .select("code, romanization_system")
            .eq("has_romanization", True)
            .eq("is_active", True)
            .neq("romanization_system", "none")
            .execute()
            .data
        )
        return {r["code"]: r["romanization_system"] for r in rows}
    except Exception as e:
        logger.warning(f"Could not load romanization config from DB: {e}")
        # Fallback hardcode nếu DB không accessible
        return {"zh": "pinyin", "ja": "romaji", "ko": "hangul-roman"}


def get_romanization_system(lang_code: str) -> str | None:
    """
    Trả về tên romanization system cho ngôn ngữ.
    Đọc từ DB (cached). Thêm ngôn ngữ mới chỉ cần UPDATE language_config.
    """
    return _load_romanization_from_db().get(lang_code)


def invalidate_romanization_cache():
    """Gọi khi admin update language_config (vd qua API)."""
    _load_romanization_from_db.cache_clear()


def get_language_name(lang_code: str) -> str:
    return LANGUAGE_NAMES.get(lang_code, lang_code)


def get_difficulty_framework(source_language: str) -> dict:
    return DIFFICULTY_FRAMEWORKS.get(source_language, DIFFICULTY_FRAMEWORKS["en"])


class GrammarAnalyzer:

    def __init__(self):
        if not settings.ai_runtime_api_key:
            logger.warning("⚠️ AI API Key not configured")
        self.client = OpenAI(
            api_key=settings.ai_runtime_api_key,
            base_url=settings.AI_BASE_URL,
            timeout=settings.AI_PROVIDER_TIMEOUT_SECONDS,
            max_retries=0,
        )
        self.model_name = settings.AI_MODEL_NAME

    # ──────────────────────────────────────────────────────────────────────────
    # translate_batch() – chỉ dịch, dùng khi import video
    # ──────────────────────────────────────────────────────────────────────────

    async def translate_batch(
        self,
        sentences: List[str],
        target_language: str,
        source_language: str = "en",
    ) -> List[Optional[str]]:
        """
        Dịch danh sách câu sang target_language.
        Chỉ dịch, KHÔNG phân tích vocab/grammar → rất nhanh và rẻ.

        Returns:
            List bản dịch, cùng thứ tự. None cho câu thất bại.
        """
        if not sentences:
            return []

        src = get_language_name(source_language)
        tgt = get_language_name(target_language)

        # Dùng XML tags thay vì numbered list để AI không bắt chước format
        sentences_xml = "\n".join(f"<s id='{i+1}'>{s}</s>" for i, s in enumerate(sentences))

        prompt = f"""Translate each <s> tag from {src} to {tgt}.
Rules:
- Output ONLY a JSON array of strings, one per sentence, same order as input
- Each string is a plain translation — NO numbering, NO bullets, NO markdown
- Keep each translation as a single flat string even if input has list-like content
- IMPORTANT: If your translation contains double quotes ("), replace them with single quotes (') to keep JSON valid
- Array must have exactly {len(sentences)} elements

Input:
{sentences_xml}

Output (exactly {len(sentences)} strings):
["translation of s1", "translation of s2", ...]"""

        try:
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            f"You are a professional {src}-to-{tgt} translator. "
                            f"Translate text inside <s> tags. "
                            "Return ONLY a valid JSON array of strings — "
                            "no numbered lists, no bullets, no markdown inside strings. "
                            "Each array element is one flat translated sentence."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
                max_tokens=min(max(len(sentences) * 300, 2000), 8000),
            )
            raw = response.choices[0].message.content
            result = _parse_translation_array(raw, len(sentences))

            # Kiểm tra truncation: nếu nhiều hơn 30% câu bị None → retry từng câu nhỏ hơn
            none_count = sum(1 for x in result if x is None)
            if none_count > len(sentences) * 0.3 and len(sentences) > 1:
                logger.warning(
                    f"translate_batch: {none_count}/{len(sentences)} None → retrying in smaller batches"
                )
                return await _translate_retry_small(self, sentences, src, tgt)

            return result
        except Exception as e:
            logger.error(f"translate_batch error: {e}")

        return [None] * len(sentences)

    # ──────────────────────────────────────────────────────────────────────────
    # analyze_sentence() – phân tích 1 câu (on-demand)
    # ──────────────────────────────────────────────────────────────────────────

    async def analyze_sentence(
        self,
        text: str,
        source_language: str = "en",
        user_language: str = "vi",
        include_translation: bool = False,
        include_structure: bool = True,
    ) -> Dict:
        """
        Phân tích đầy đủ 1 câu: vocab + grammar + cấu trúc + phiên âm.
        Dùng khi user bấm "Giải thích" trên 1 câu subtitle.

        Args:
            text:               Câu cần phân tích
            source_language:    Ngôn ngữ của câu
            user_language:      Ngôn ngữ giải thích cho user
            include_translation: Có dịch câu không (thường False – đã có sẵn)
            include_structure:  Có phân tích cấu trúc câu không
        """
        framework = get_difficulty_framework(source_language)
        rom_system = get_romanization_system(source_language)
        src_name = get_language_name(source_language)
        usr_name = get_language_name(user_language)

        prompt = _build_single_prompt(
            text=text,
            src_name=src_name,
            usr_name=usr_name,
            framework=framework,
            rom_system=rom_system,
            include_structure=include_structure,
            include_translation=include_translation,
            target_language=user_language if include_translation else None,
        )

        try:
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            f"You are an expert {src_name} language teacher. "
                            f"Explain in {usr_name}. Return valid JSON only, no markdown."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=2000,
            )
            content = _clean_json(response.choices[0].message.content)
            result = json.loads(content)
            return _post_process(result, source_language, user_language, include_translation)

        except Exception as e:
            logger.error(f"analyze_sentence error: {e}")
            return _fallback(source_language, user_language, include_translation)

    # ──────────────────────────────────────────────────────────────────────────
    # analyze_batch() – phân tích nhiều câu (prewarm)
    # ──────────────────────────────────────────────────────────────────────────

    async def analyze_batch(
        self,
        sentences: List[str],
        source_language: str = "en",
        user_language: str = "vi",
        include_translation: bool = False,
        include_structure: bool = False,
    ) -> List[Dict]:
        """
        Phân tích vocab + grammar cho nhiều câu cùng lúc.
        Dùng cho prewarm, KHÔNG dùng khi import.
        """
        if not sentences:
            return []

        n = len(sentences)
        framework = get_difficulty_framework(source_language)
        rom_system = get_romanization_system(source_language)
        src_name = get_language_name(source_language)
        usr_name = get_language_name(user_language)

        numbered = "\n".join(f"{i+1}. {s}" for i, s in enumerate(sentences))
        max_tokens = min(n * 600, 16000)

        prompt = _build_batch_prompt(
            numbered_sentences=numbered,
            n=n,
            src_name=src_name,
            usr_name=usr_name,
            framework=framework,
            rom_system=rom_system,
            include_structure=include_structure,
            include_translation=include_translation,
            target_language=user_language if include_translation else None,
        )

        try:
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            f"You are an expert {src_name} language teacher. "
                            f"Explain in {usr_name}. Return valid JSON only, no markdown."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=max_tokens,
            )
            content = _clean_json(response.choices[0].message.content)

            try:
                data = json.loads(content)
                analyses = data.get("analyses", [])
            except json.JSONDecodeError:
                analyses = _recover_truncated(content)
                if not analyses:
                    return [
                        _fallback(source_language, user_language, include_translation)
                        for _ in range(n)
                    ]

            results = []
            for i in range(n):
                a = analyses[i] if i < len(analyses) else {}
                results.append(
                    _post_process(a, source_language, user_language, include_translation)
                )
            return results

        except Exception as e:
            logger.error(f"analyze_batch error: {e}", exc_info=True)
            return [
                _fallback(source_language, user_language, include_translation)
                for _ in range(n)
            ]

    # ──────────────────────────────────────────────────────────────────────────
    # Legacy (backward compatibility)
    # ──────────────────────────────────────────────────────────────────────────

    async def detect_grammar_errors(
        self, text: str, source_language: str = "en"
    ) -> list:
        """Detect grammar errors only (legacy)."""
        src = get_language_name(source_language)
        prompt = f"""Analyze for grammar errors in this {src} text.
Text: "{text}"

Return JSON array (empty [] if no errors):
[
  {{
    "error_type": "subject_verb_agreement|tense|article|preposition|word_order|...",
    "wrong": "incorrect part",
    "correct": "correction",
    "explanation": "why",
    "severity": "minor|moderate|serious"
  }}
]"""
        try:
            resp = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": "Grammar checker. Return JSON only."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
                max_tokens=1000,
            )
            return json.loads(_clean_json(resp.choices[0].message.content))
        except Exception as e:
            logger.error(f"detect_grammar_errors error: {e}")
            return []

    async def explain_grammar_rule(
        self,
        rule_code: str,
        source_language: str = "en",
        explain_language: str = "vi",
    ) -> Dict:
        """Explain a grammar rule (legacy)."""
        src = get_language_name(source_language)
        exp = get_language_name(explain_language)
        prompt = f"""Explain this {src} grammar rule: "{rule_code}"
Explain in {exp}.

Return JSON:
{{
  "rule_name": "name",
  "explanation": "explanation in {exp}",
  "structure": "grammatical structure pattern",
  "examples_correct": [{{"sentence": "example", "note": "note in {exp}"}}],
  "examples_incorrect": [{{"sentence": "wrong", "correction": "fix", "reason": "reason in {exp}"}}],
  "tips": ["tip in {exp}"]
}}"""
        try:
            resp = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": f"Grammar teacher. Explain in {exp}."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.4,
                max_tokens=2000,
            )
            return json.loads(_clean_json(resp.choices[0].message.content))
        except Exception as e:
            logger.error(f"explain_grammar_rule error: {e}")
            return {}


# ──────────────────────────────────────────────────────────────────────────────
# Module-level helpers (không phụ thuộc vào instance)
# ──────────────────────────────────────────────────────────────────────────────

def _build_single_prompt(
    text: str,
    src_name: str,
    usr_name: str,
    framework: dict,
    rom_system: Optional[str],
    include_structure: bool,
    include_translation: bool,
    target_language: Optional[str],
) -> str:
    levels_str = "|".join(framework["levels"])
    fw_name = framework["name"]
    mid_level = framework["levels"][len(framework["levels"]) // 2]

    rom_field = (
        f'\n  "{rom_system}": "full sentence {rom_system}",'
        if rom_system else ""
    )

    translation_field = ""
    if include_translation and target_language:
        tgt = get_language_name(target_language)
        translation_field = f'\n  "translation_{target_language}": "{tgt} translation of the sentence",'

    structure_block = ""
    if include_structure:
        structure_block = """,
  "sentence_structure": {
    "subject": "who/what (null if not applicable)",
    "verb": "main verb (null if not applicable)",
    "object": "what (null if not applicable)",
    "pattern": "e.g. SVO, SOV, topic-comment, V2, etc."
  }"""

    return f"""Analyze this {src_name} sentence for a language learner.
Sentence: "{text}"
Explain in {usr_name}.

Return ONLY valid JSON (no markdown):
{{
  "vocabulary": [
    {{
      "word": "word or phrase",
      "meaning": "definition in {usr_name}",
      "type": "noun|verb|adjective|adverb|phrasal_verb|idiom|particle|classifier|...",
      "pronunciation": "/IPA/ or native script pronunciation",
      "romanization": "{rom_system} romanization or null",
      "example": "another example sentence"
    }}
  ],
  "grammar_notes": [
    {{
      "type": "slang|idiom|grammar_point|tense|particle|classifier|honorific|...",
      "word": "the word or phrase",
      "note": "explanation in {usr_name}",
      "correction": "corrected form if error, else null",
      "severity": "info|warning|error"
    }}
  ],
  "has_slang": false,
  "has_idiom": false,
  "has_grammar_error": false,
  "difficulty_level": "{mid_level}",
  "word_count": {len(text.split())}{rom_field}{translation_field}{structure_block}
}}

Rules:
- Extract 2-5 key vocabulary words/phrases worth learning
- difficulty_level MUST be one of: {levels_str} ({fw_name} scale)
- All meanings and notes MUST be in {usr_name}
- grammar_notes: only if slang/idiom/grammar point/error worth noting, else []
- romanization: only if applicable for {src_name}, else null
- Be concise and practical for learners
"""


def _build_batch_prompt(
    numbered_sentences: str,
    n: int,
    src_name: str,
    usr_name: str,
    framework: dict,
    rom_system: Optional[str],
    include_structure: bool,
    include_translation: bool,
    target_language: Optional[str],
) -> str:
    levels_str = "|".join(framework["levels"])
    fw_name = framework["name"]
    mid_level = framework["levels"][len(framework["levels"]) // 2]

    rom_field = f'"romanization_sentence": "sentence {rom_system}",' if rom_system else ""
    trans_field = ""
    if include_translation and target_language:
        tgt = get_language_name(target_language)
        trans_field = f'"translation_{target_language}": "{tgt} translation",'

    struct_field = ""
    if include_structure:
        struct_field = '"sentence_structure": {"subject": null, "verb": null, "object": null, "pattern": null},'

    return f"""Analyze these {n} {src_name} sentences for language learners.
Explain in {usr_name}. Return ONLY valid JSON, no markdown.

Sentences:
{numbered_sentences}

Return format:
{{
  "analyses": [
    {{
      "sentence_number": 1,
      "vocabulary": [
        {{
          "word": "word",
          "meaning": "definition in {usr_name}",
          "type": "noun|verb|adjective|phrasal_verb|idiom|particle|...",
          "pronunciation": "/IPA/",
          "romanization": "romanization or null",
          "example": "example sentence"
        }}
      ],
      "grammar_notes": [],
      {rom_field}
      {trans_field}
      {struct_field}
      "has_slang": false,
      "has_idiom": false,
      "has_grammar_error": false,
      "difficulty_level": "{mid_level}",
      "word_count": 0
    }}
  ]
}}

Rules:
- Extract 2-4 key vocabulary per sentence
- difficulty_level MUST be one of: {levels_str} ({fw_name} scale)
- All meanings MUST be in {usr_name}
- grammar_notes: only if notable, else []
- Be concise
"""


def _post_process(
    result: Dict,
    source_language: str,
    user_language: str,
    include_translation: bool,
) -> Dict:
    result.setdefault("vocabulary", [])
    result.setdefault("grammar_notes", [])
    result.setdefault("has_slang", False)
    result.setdefault("has_idiom", False)
    result.setdefault("has_grammar_error", False)
    result.setdefault("sentence_structure", None)
    result.setdefault("word_count", 0)

    # Validate difficulty theo DB CHECK constraint
    framework = get_difficulty_framework(source_language)
    all_db_valid = {
        v for fw in DIFFICULTY_FRAMEWORKS.values() for v in fw["levels"]
    }
    dl = result.get("difficulty_level")
    if not dl or dl not in all_db_valid:
        mid = framework["levels"][len(framework["levels"]) // 2]
        result["difficulty_level"] = mid if dl else None

    # Xóa romanization key không cần thiết
    rom_system = get_romanization_system(source_language)

    # Xoá các romanization field không phải của source_language
    all_rom_systems = set(_load_romanization_from_db().values())  # vd {"pinyin","romaji","hangul-roman"}
    for sys_name in all_rom_systems:
        if sys_name != rom_system and sys_name in result:
            del result[sys_name]

    # Chuẩn hoá key "romanization" (nếu bạn chỉ dùng 1 key chung)
    # Nếu source_language có romanization system thì giữ result["romanization"] như model trả về.
    # Nếu không có thì ép romanization = None (tránh bậy)
    if not rom_system:
        result["romanization"] = None
        
    # Xóa translation key nếu không yêu cầu
    if not include_translation:
        result.pop(f"translation_{user_language}", None)

    return result


def _fallback(
    source_language: str,
    user_language: str,
    include_translation: bool,
) -> Dict:
    framework = get_difficulty_framework(source_language)
    fb = {
        "vocabulary": [],
        "grammar_notes": [],
        "sentence_structure": None,
        "has_slang": False,
        "has_idiom": False,
        "has_grammar_error": False,
        "difficulty_level": None,
        "word_count": 0,
    }
    if include_translation:
        fb[f"translation_{user_language}"] = None
    rom = get_romanization_system(source_language)
    if rom:
        fb[rom] = None
    return fb


def _clean_json(content: str) -> str:
    content = content.strip()
    if content.startswith("```json"):
        content = content[7:]
    if content.startswith("```"):
        content = content[3:]
    if content.endswith("```"):
        content = content[:-3]
    return content.strip()


async def _translate_one(analyzer, sentence: str, src: str, tgt: str) -> str | None:
    """Dịch 1 câu duy nhất — không thể truncate."""
    try:
        response = analyzer.client.chat.completions.create(
            model=analyzer.model_name,
            messages=[
                {"role": "system", "content": f"Translate from {src} to {tgt}. Return only the translated text, no quotes, no explanation."},
                {"role": "user", "content": sentence},
            ],
            temperature=0.1,
            max_tokens=500,
        )
        result = response.choices[0].message.content.strip().strip('"').strip("'")
        return result if result else None
    except Exception as e:
        logger.warning(f"_translate_one error: {e}")
        return None


async def _translate_retry_small(analyzer, sentences: list, src: str, tgt: str) -> list:
    """
    Retry dịch khi batch lớn bị truncate.
    Bước 1: batch 3 câu.
    Bước 2: nếu vẫn None → dịch từng câu 1-1.
    """
    results = [None] * len(sentences)
    mini_batch_size = 3

    # Bước 1: batch 3 câu
    for i in range(0, len(sentences), mini_batch_size):
        mini_batch = sentences[i:i + mini_batch_size]
        sentences_xml = "\n".join(f"<s id='{j+1}'>{s}</s>" for j, s in enumerate(mini_batch))
        prompt = (
            f"Translate each <s> tag from {src} to {tgt}. "
            f"Return ONLY a JSON array of {len(mini_batch)} strings. No markdown, no bullets.\n\n"
            f"{sentences_xml}\n\n"
            f'Output: ["t1", "t2"...]'
        )
        try:
            response = analyzer.client.chat.completions.create(
                model=analyzer.model_name,
                messages=[
                    {"role": "system", "content": f"You are a {src}-to-{tgt} translator. Return only JSON array."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
                max_tokens=min(len(mini_batch) * 500, 2000),
            )
            raw = response.choices[0].message.content
            mini_result = _parse_translation_array(raw, len(mini_batch))
            for j, val in enumerate(mini_result):
                if val is not None:
                    results[i + j] = val
        except Exception as e:
            logger.warning(f"_translate_retry_small chunk {i//mini_batch_size+1} error: {e}")

    # Bước 2: dịch từng câu 1-1 cho những câu vẫn còn None
    still_none = [i for i, v in enumerate(results) if v is None]
    if still_none:
        logger.warning(f"_translate_retry_small: {len(still_none)} sentences still None → translating 1-by-1")
        for i in still_none:
            val = await _translate_one(analyzer, sentences[i], src, tgt)
            if val:
                results[i] = val

    real = sum(1 for x in results if x is not None)
    logger.info(f"_translate_retry_small: recovered {real}/{len(sentences)} sentences")
    return results


def _parse_translation_array(raw: str, expected: int) -> list:
    """
    Parse AI response thành list bản dịch.
    Xử lý các trường hợp AI trả về format không chuẩn:
      - JSON array thuần: ["a", "b", ...]
      - JSON object bọc ngoài: {"translations": ["a", "b"]}
      - Numbered list dạng text: 1. abc\n2. def
      - JSON bị lỗi dấu nháy đơn → thay thế rồi parse lại
    """
    import json, re

    text = _clean_json(raw)

    # 1. Parse thẳng JSON array
    try:
        result = json.loads(text)
        if isinstance(result, list):
            result = [str(x) if x is not None else None for x in result]
            while len(result) < expected:
                result.append(None)
            return result[:expected]
        # Trường hợp object: {"translations": [...]} hoặc {"data": [...]}
        if isinstance(result, dict):
            for v in result.values():
                if isinstance(v, list) and len(v) > 0:
                    v = [str(x) if x is not None else None for x in v]
                    while len(v) < expected:
                        v.append(None)
                    return v[:expected]
    except json.JSONDecodeError:
        pass

    # 2. Tìm array [...] trong text (AI có thể thêm chú thích xung quanh)
    m = re.search(r'\[.*\]', text, re.DOTALL)
    if m:
        try:
            result = json.loads(m.group())
            if isinstance(result, list):
                result = [str(x) if x is not None else None for x in result]
                while len(result) < expected:
                    result.append(None)
                return result[:expected]
        except json.JSONDecodeError:
            pass

    # 3. Thay dấu nháy đơn nằm trong string thành escaped (heuristic)
    # Ví dụ: ["I'm fine", "it's ok"] → AI đôi khi không escape apostrophe
    try:
        # Dùng regex tìm tất cả string values trong array
        fixed = re.sub(
            r"(?<=[\[,])\s*'([^']*)'\s*(?=[,\]])",
            lambda m: json.dumps(m.group(1), ensure_ascii=False),
            text
        )
        result = json.loads(fixed)
        if isinstance(result, list):
            result = [str(x) if x is not None else None for x in result]
            while len(result) < expected:
                result.append(None)
            return result[:expected]
    except Exception:
        pass

    # 4. Fallback: parse numbered list dạng text
    # "1. Câu dịch\n2. Câu dịch"
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    numbered = []
    for line in lines:
        m = re.match(r'^\d+\.\s*(.+)$', line)
        if m:
            numbered.append(m.group(1).strip('"').strip("'"))
    if len(numbered) >= expected // 2:  # ít nhất 50% là đủ
        while len(numbered) < expected:
            numbered.append(None)
        return numbered[:expected]

    # ── Bước 5: Newline-based recovery ─────────────────────────────────────────
    # Mỗi câu dịch thường nằm trên 1 dòng → split theo newline rồi extract
    # Xử lý được cả unescaped quotes bên trong string (AI hay làm)
    newline_recovered = []
    for line in text.split('\n'):
        line = line.strip().strip(',')
        if line.startswith('['):
            line = line[1:]
        if line.endswith(']'):
            line = line[:-1]
        line = line.strip().strip(',').strip()
        if line.startswith('"') and '"' in line[1:]:
            content_inner = line[1:]
            last_q = content_inner.rfind('"')
            if last_q > 0:
                val = content_inner[:last_q].strip()
                if len(val) > 5:
                    newline_recovered.append(val)

    if len(newline_recovered) >= 1:
        actual_count = len(newline_recovered)
        while len(newline_recovered) < expected:
            newline_recovered.append(None)
        logger.warning(
            f"_parse_translation_array: newline recovery {actual_count}/{expected} real items"
        )
        return newline_recovered[:expected]

    # ── Bước 6: Regex partial recovery (fallback cuối) ───────────────────────
    complete_strings = re.findall(r'"((?:[^"\\]|\\.)*)"', text)
    recovered = [s for s in complete_strings if len(s) > 5]
    actual_count = len(recovered)
    if actual_count >= 1:
        while len(recovered) < expected:
            recovered.append(None)
        logger.warning(
            f"_parse_translation_array: regex recovery {actual_count}/{expected} real items"
        )
        return recovered[:expected]

    logger.warning(f"_parse_translation_array: could not parse, raw[:200]={raw[:200]}")
    return [None] * expected


def _recover_truncated(content: str) -> list:
    """Cố phục hồi JSON bị cắt ngắn."""
    try:
        last = content.rfind("},")
        if last == -1:
            return []
        trimmed = content[:last + 1] + "]}"
        if '"analyses"' not in trimmed:
            trimmed = '{"analyses": [' + content[:last + 1] + "]}"
        return json.loads(trimmed).get("analyses", [])
    except Exception:
        return []
