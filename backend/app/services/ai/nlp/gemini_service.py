from openai import OpenAI
from app.core.config import settings
import json
import logging

logger = logging.getLogger(__name__)

class GeminiService:
    """
    AI service for advanced features beyond basic grammar analysis
    
    Used for:
    - Explain Mode (detailed explanations)
    - Word definitions with multi-language support
    - Grammar rule explanations
    - Custom AI queries
    
    ⚠️ NOTE: Basic grammar/vocabulary analysis is done in GrammarAnalyzer
    This service is for more advanced, user-facing AI features
    """
    
    def __init__(self):
        if not settings.ai_runtime_api_key:
            logger.warning("⚠️ Cảnh báo: Chưa có API Key")

        self.client = OpenAI(
            api_key=settings.ai_runtime_api_key,
            base_url=settings.AI_BASE_URL,
            timeout=settings.AI_PROVIDER_TIMEOUT_SECONDS,
            max_retries=0,
        )
        self.model_name = settings.AI_MODEL_NAME

    # ============================================
    # Word Definitions (Multi-language)
    # ============================================
    
    async def get_word_definition(
        self, 
        word: str,
        target_languages: list = None,  # ⭐ Multi-language support
        include_examples: bool = True,
        user_language: str = "vi"  # ⭐ User's preferred explanation language
    ) -> dict:
        """
        Get detailed word definition with multi-language support
        
        Args:
            word: English word to define
            target_languages: Target languages for meanings (default: ["vi", "zh", "en"])
            include_examples: Include example sentences
            user_language: User's preferred language for explanations
        
        Returns:
            Dictionary with word info in multiple languages
        """
        if target_languages is None:
            target_languages = ["vi", "zh", "en"]
        
        # Build language-specific meaning fields
        meaning_fields = ""
        for lang in target_languages:
            lang_name = self._get_language_name(lang)
            meaning_fields += f'\n    "definition_{lang}": "{lang_name} meaning",'
        
        # Build example fields
        example_fields = ""
        if include_examples:
            for lang in target_languages:
                if lang != "en":  # English examples already included
                    example_fields += f'\n        "translation_{lang}": "translation",'
        
        prompt = f"""Provide detailed information about this English word: "{word}"

Return ONLY valid JSON (no markdown):
{{
    "word": "{word}",
    "pronunciation": "/IPA/",
    "word_type": "noun|verb|adjective|adverb|phrasal_verb|idiom",{meaning_fields}
    "difficulty_level": "A1|A2|B1|B2|C1|C2",
    "frequency": "common|uncommon|rare",
    "synonyms": ["synonym1", "synonym2"],
    "antonyms": ["antonym1", "antonym2"]
"""
        
        if include_examples:
            prompt += f""",
    "example_sentences": [
        {{
            "text": "English example sentence",{example_fields}
            "context": "formal|informal|casual"
        }},
        {{
            "text": "Another example",{example_fields}
            "context": "formal|informal|casual"
        }}
    ]
"""
        
        prompt += """
}}

Rules:
- Provide clear, concise definitions
- Use Simplified Chinese (简体中文) for Chinese
- Include 2-3 example sentences showing different uses
- Mark formality level (formal/informal/casual)
"""
        
        try:
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {
                        "role": "system", 
                        "content": f"You are a multilingual English dictionary. Explain in {user_language} when needed."
                    },
                    {
                        "role": "user", 
                        "content": prompt
                    }
                ],
                temperature=0.3,
                max_tokens=2000  # ⭐ Enough for multi-language
            )
            
            content = response.choices[0].message.content
            clean_text = self._clean_json_response(content)
            
            return json.loads(clean_text)
            
        except json.JSONDecodeError as je:
            logger.error(f"JSON parse error in word definition: {je}")
            logger.error(f"Response was: {content[:200]}")
            return self._get_fallback_word_definition(word, target_languages)
            
        except Exception as e:
            logger.error(f"Error getting word definition: {e}")
            return self._get_fallback_word_definition(word, target_languages)
    
    # ============================================
    # Explain Mode (Multi-language)
    # ============================================
    
    async def explain_sentence(
        self,
        text: str,
        context: str = None,
        explain_language: str = "vi",
        user_language: str = None,      # alias: subtitle_service gọi user_language=
        source_language: str = "en",
        include_structure: bool = True,
        include_pronunciation: bool = True,
        target_translations: list = None
    ) -> dict:
        """
        Detailed sentence explanation for "Explain Mode"
        
        Args:
            text: English sentence to explain
            context: Optional user question/context
            explain_language: Language for explanation ("vi", "zh", "en")
            include_structure: Include grammar structure
            include_pronunciation: Include pronunciation tips
            target_translations: Languages to translate to (default: ["vi", "zh"])
        
        Returns:
            Detailed explanation in requested language
        """
        # user_language override explain_language
        if user_language:
            explain_language = user_language

        if target_translations is None:
            target_translations = [explain_language]

        lang_instruction = {
            "vi": "Explain in Vietnamese (Giải thích bằng tiếng Việt)",
            "zh": "Explain in Chinese (用中文解释)",
            "en": "Explain in English",
        }.get(explain_language, "Explain in Vietnamese")
        
        # Build translation fields
        translation_fields = ""
        for lang in target_translations:
            lang_name = self._get_language_name(lang)
            translation_fields += f'\n    "translation_{lang}": "{lang_name} translation",'
        
        prompt = f"""Explain this English sentence in detail.

Sentence: "{text}"
"""
        if context:
            prompt += f"\nUser question: {context}\n"
        
        structure_field = ""
        if include_structure:
            structure_field = """,
    "sentence_structure": {"subject": "s", "verb": "v", "object": "o", "pattern": "SVO"}"""

        pronunciation_field = ""
        if include_pronunciation:
            pronunciation_field = """,
    "pronunciation_guide": {"difficult_words": ["w1"], "ipa": "/ipa/", "tips": "tip"}"""

        prompt += f"""
{lang_instruction}

Return ONLY valid JSON. All strings must be plain text — NO markdown, NO **bold**, NO bullets, NO newlines inside strings.

{{
    "simple_explanation": "Clear explanation for beginners, 2-3 sentences",
    "detailed_breakdown": "Thorough grammar and vocabulary analysis, as detailed as needed",{translation_fields}
    "key_vocabulary": [
        {{"word": "word", "meaning": "full meaning in {explain_language}", "type": "noun/verb/adj/etc", "usage_note": "how and when to use"}}
    ],
    "grammar_points": [
        {{"point": "grammar rule name", "explanation": "clear explanation in {explain_language}", "example": "example sentence"}}
    ],
    "cultural_context": "Cultural or contextual notes relevant to understanding",
    "usage_tips": "Practical tips on when and how to use this expression",
    "common_mistakes": "Common mistakes learners make with this"{structure_field}{pronunciation_field}
}}
"""
        
        try:
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            f"You are an expert multilingual language teacher explaining in {explain_language}. "
                            "RULES FOR JSON OUTPUT: "
                            "1. Return ONLY valid JSON — no text before or after the JSON object. "
                            "2. All string values must be plain text — absolutely NO markdown, NO **bold**, NO *italic*, NO bullet points (•), NO numbered lists inside strings, NO newlines (\n) inside strings. "
                            "3. Be detailed and thorough in your explanations. "
                            "4. key_vocabulary: 5-8 important words. grammar_points: 3-5 points."
                        )
                    },
                    {
                        "role": "user", 
                        "content": prompt
                    }
                ],
                temperature=0.4,
                max_tokens=8000
            )

            content = response.choices[0].message.content
            try:
                return self._repair_json(content)
            except Exception as je:
                logger.error(f"explain_sentence JSON error: {je}")
                logger.error(f"Raw (500c): {content[:500]}")
                return self._get_fallback_explanation(explain_language)

        except Exception as e:
            logger.error(f"explain_sentence error: {e}")
            return self._get_fallback_explanation(explain_language)
    
    # ============================================
    # Grammar Rule Explanation (Multi-language)
    # ============================================
    
    async def explain_grammar_rule(
        self,
        rule_name: str,
        explain_language: str = "vi",
        include_exercises: bool = False
    ) -> dict:
        """
        Explain a specific grammar rule
        
        Args:
            rule_name: Grammar rule (e.g., "present_perfect", "passive_voice")
            explain_language: Explanation language ("vi", "zh", "en")
            include_exercises: Include practice exercises
        
        Returns:
            Detailed grammar rule explanation
        """
        lang_instruction = {
            "vi": "Explain in Vietnamese (Giải thích bằng tiếng Việt)",
            "zh": "Explain in Chinese (用中文解释)",
            "en": "Explain in English",
        }.get(explain_language, "Explain in Vietnamese")
        
        prompt = f"""Explain this English grammar rule: "{rule_name}"
{lang_instruction}

Return ONLY valid JSON (no markdown):
{{
    "rule_name": "Official grammar rule name",
    "simple_explanation": "Easy explanation for beginners",
    "detailed_explanation": "Detailed explanation with theory",
    "formula": "Grammar formula (if applicable)",
    "when_to_use": "When to use this rule",
    "when_not_to_use": "When NOT to use it",
    "examples_correct": [
        {{
            "sentence": "Correct example 1",
            "explanation": "Why this is correct",
            "translation_{explain_language}": "translation"
        }},
        {{
            "sentence": "Correct example 2",
            "explanation": "Why this is correct",
            "translation_{explain_language}": "translation"
        }}
    ],
    "examples_incorrect": [
        {{
            "sentence": "Incorrect example 1",
            "error": "What's wrong",
            "correction": "Corrected version",
            "explanation": "Why it's wrong"
        }}
    ],
    "common_mistakes": [
        {{
            "mistake": "Common mistake 1",
            "why": "Why learners make this mistake",
            "how_to_avoid": "How to avoid it"
        }}
    ],
    "related_rules": ["Related rule 1", "Related rule 2"],
    "difficulty_level": "A1|A2|B1|B2|C1|C2",
    "tips": ["Tip 1", "Tip 2", "Tip 3"]
"""
        
        if include_exercises:
            prompt += """,
    "practice_exercises": [
        {
            "question": "Fill in the blank: I ___ (see) this movie before.",
            "answer": "have seen",
            "explanation": "Why this is the answer"
        }
    ]
"""
        
        prompt += """
}}

Rules:
- Be pedagogical and clear
- Use everyday examples
- Explain WHY, not just WHAT
- Include Vietnamese/Chinese translations
"""
        
        try:
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {
                        "role": "system", 
                        "content": f"You are a grammar expert. Explain in {explain_language}."
                    },
                    {
                        "role": "user", 
                        "content": prompt
                    }
                ],
                temperature=0.3,
                max_tokens=3000
            )
            
            content = response.choices[0].message.content
            clean_text = self._clean_json_response(content)
            
            return json.loads(clean_text)
            
        except Exception as e:
            logger.error(f"Error explaining grammar rule: {e}")
            return {}
    
    # ============================================
    # Batch Explanations (for multiple sentences)
    # ============================================
    
    async def explain_batch(
        self,
        sentences: list,
        explain_language: str = "vi",
        concise: bool = True  # ⭐ Concise mode for efficiency
    ) -> list:
        """
        Explain multiple sentences at once (more efficient)
        
        Args:
            sentences: List of English sentences
            explain_language: Language for explanations
            concise: Use concise explanations (faster)
        
        Returns:
            List of explanations
        """
        if not sentences:
            return []
        
        # ⚠️ For now, process one by one
        # TODO: Implement true batch if max_tokens allows
        results = []
        for sentence in sentences:
            try:
                explanation = await self.explain_sentence(
                    sentence,
                    explain_language=explain_language,
                    include_structure=not concise,  # Skip structure if concise
                    include_pronunciation=not concise  # Skip pronunciation if concise
                )
                results.append(explanation)
            except Exception as e:
                logger.error(f"Error explaining sentence in batch: {e}")
                results.append(self._get_fallback_explanation(explain_language))
        
        return results
    
    # ============================================
    # Custom AI Query (Flexible)
    # ============================================
    
    async def custom_query(
        self,
        query: str,
        context: str = None,
        response_language: str = "vi",
        max_tokens: int = 2000
    ) -> dict:
        """
        General-purpose AI query for custom features
        
        Args:
            query: User's question
            context: Additional context
            response_language: Response language
            max_tokens: Max response length
        
        Returns:
            AI response
        """
        prompt = f"""User question: {query}
"""
        if context:
            prompt += f"\nContext: {context}\n"
        
        prompt += f"""
Respond in {self._get_language_name(response_language)}.
Return ONLY valid JSON:
{{
    "answer": "Your detailed answer",
    "confidence": "high|medium|low",
    "sources": ["source1", "source2"] (if applicable),
    "follow_up_questions": ["question1", "question2"]
}}
"""
        
        try:
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {
                        "role": "system", 
                        "content": f"You are a helpful English learning assistant. Respond in {response_language}."
                    },
                    {
                        "role": "user", 
                        "content": prompt
                    }
                ],
                temperature=0.5,
                max_tokens=max_tokens
            )
            
            content = response.choices[0].message.content
            clean_text = self._clean_json_response(content)
            
            return json.loads(clean_text)
            
        except Exception as e:
            logger.error(f"Error in custom query: {e}")
            return {
                "answer": "Sorry, I couldn't process your question.",
                "confidence": "low",
                "sources": [],
                "follow_up_questions": []
            }
    
    # ============================================
    # Helper Methods
    # ============================================
    
    def _clean_json_response(self, content: str) -> str:
        """Clean JSON response from markdown"""
        content = content.strip()
        
        # Remove markdown code blocks
        if content.startswith("```json"):
            content = content[7:]
        if content.startswith("```"):
            content = content[3:]
        if content.endswith("```"):
            content = content[:-3]
        
        return content.strip()

    def _repair_json(self, raw: str) -> dict:
        """Parse JSON dù bị truncate. Thử nhiều chiến lược."""
        import json, re
        text = self._clean_json_response(raw)

        # Bước 1: parse thẳng
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Bước 2: tìm } cuối cùng tạo JSON hợp lệ
        for i in range(len(text) - 1, -1, -1):
            if text[i] == '}':
                try:
                    return json.loads(text[:i+1])
                except json.JSONDecodeError:
                    continue

        # Bước 3: xóa dòng bị cắt, đóng braces còn thiếu
        lines = text.rstrip().splitlines()
        depth = text.count('{') - text.count('}')
        # Xóa dòng cuối nếu có vẻ chưa hoàn chỉnh
        if lines:
            last = lines[-1].rstrip()
            if last.endswith(','):
                lines[-1] = last[:-1]
            elif not any(last.endswith(c) for c in ['"', '}', ']', 'null', 'true', 'false']) and not re.search(r'\d$', last):
                lines.pop()
            if lines and lines[-1].rstrip().endswith(','):
                lines[-1] = lines[-1].rstrip()[:-1]
        candidate = '\n'.join(lines) + ('}' * max(depth, 1))
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

        raise ValueError(f"Cannot repair JSON, first 200c: {text[:200]}")

    def _get_language_name(self, lang_code: str) -> str:
        """Get language name from code"""
        language_names = {
            "vi": "Vietnamese",
            "zh": "Chinese",
            "ja": "Japanese",
            "ko": "Korean",
            "en": "English",
            "es": "Spanish",
            "fr": "French",
            "de": "German",
        }
        return language_names.get(lang_code, lang_code)
    
    def _get_fallback_word_definition(self, word: str, target_languages: list) -> dict:
        """Fallback when word definition fails"""
        fallback = {
            "word": word,
            "pronunciation": "N/A",
            "word_type": "unknown",
            "difficulty_level": "B1",
            "frequency": "unknown",
            "synonyms": [],
            "antonyms": [],
            "example_sentences": []
        }
        
        # Add definition fields for each language
        for lang in target_languages:
            fallback[f"definition_{lang}"] = f"Definition not available"
        
        return fallback
    
    def _get_fallback_explanation(self, explain_language: str) -> dict:
        """Fallback when explanation fails"""
        error_messages = {
            "vi": "Không thể giải thích câu này",
            "zh": "无法解释这个句子",
            "en": "Cannot explain this sentence"
        }
        
        return {
            "simple_explanation": error_messages.get(explain_language, "Error"),
            "detailed_breakdown": "",
            "cultural_context": "",
            "similar_expressions": [],
            "usage_tips": "",
            "common_mistakes": "",
            "key_vocabulary": [],
            "grammar_points": []
        }
    
    # ============================================
    # Legacy Methods (deprecated but kept for compatibility)
    # ============================================
    
    def extract_vocabulary(self, transcript_text: str) -> list:
        """
        ⚠️ DEPRECATED: Use GrammarAnalyzer.analyze_batch() instead
        
        Legacy method kept for backward compatibility
        """
        logger.warning("⚠️ extract_vocabulary() is deprecated. Use GrammarAnalyzer.analyze_batch() instead.")
        
        if not transcript_text:
            return []

        prompt = f"""Extract 5-7 useful English words/idioms from this text (Level B1-C1).

Text: "{transcript_text[:5000]}"

Return ONLY JSON array (no markdown):
[
    {{
        "word": "word",
        "meaning": "English definition",
        "meaning_vi": "Vietnamese meaning",
        "type": "noun|verb|idiom",
        "pronunciation": "/IPA/",
        "example": "sentence"
    }}
]
"""

        try:
            response = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": "You are a vocabulary extractor. Return JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=2000
            )
            
            content = response.choices[0].message.content
            clean_text = self._clean_json_response(content)
            return json.loads(clean_text)
            
        except Exception as e:
            logger.error(f"❌ Vocabulary extraction error: {e}")
            return []
