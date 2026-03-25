# app/features/dictionary/ai_service.py
# Dùng GeminiService để làm giàu kết quả từ điển với AI
import logging
from app.services.ai.nlp.gemini_service import GeminiService

logger = logging.getLogger(__name__)

class DictionaryAIService:
    def __init__(self):
        self._ai = GeminiService()

    async def enrich(
        self,
        word: str,
        language: str,
        base_entry: dict,
        user_language: str = "vi",
    ) -> dict:
        """
        Dùng AI để bổ sung thông tin từ điển:
        - Đồng nghĩa / trái nghĩa / từ họ hàng
        - Ví dụ câu tự nhiên
        - Mnemonic ghi nhớ
        - Sắc thái nghĩa (nuance)
        """
        word_type = base_entry.get("word_type") or "unknown"
        existing_defs = base_entry.get("definitions") or {}

        prompt = f"""Từ: "{word}" (ngôn ngữ: {language}, loại từ: {word_type})
Nghĩa cơ bản: {existing_defs}

Hãy bổ sung thêm thông tin học ngôn ngữ. Trả lời ONLY JSON (không markdown):
{{
  "synonyms": ["từ đồng nghĩa 1", "từ đồng nghĩa 2"],
  "antonyms": ["từ trái nghĩa 1"],
  "related_words": [
    {{"word": "từ liên quan", "relationship": "mô tả quan hệ", "meaning": "nghĩa"}}
  ],
  "nuances": "giải thích sắc thái nghĩa, khi nào dùng từ này",
  "natural_examples": [
    {{"sentence": "câu ví dụ tự nhiên", "translation": "bản dịch tiếng Việt"}}
  ],
  "mnemonic": "mẹo ghi nhớ từ này bằng tiếng Việt",
  "common_collocations": ["collocation 1", "collocation 2"],
  "register": "formal/informal/neutral/slang"
}}

Giải thích bằng {user_language}. Tập trung vào tính ứng dụng thực tế."""

        try:
            import json
            response = self._ai.client.chat.completions.create(
                model=self._ai.model_name,
                messages=[
                    {"role": "system", "content": f"Bạn là từ điển thông minh đa ngôn ngữ. Trả lời JSON."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.4,
                max_tokens=1500,
            )
            raw = response.choices[0].message.content
            clean = self._ai._clean_json_response(raw)
            return json.loads(clean)
        except Exception as e:
            logger.error(f"AI enrich failed for {word}: {e}")
            return {}