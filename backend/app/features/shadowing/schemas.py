# app/features/shadowing/schemas.py
from pydantic import BaseModel

class PhonemeResult(BaseModel):
    phoneme: str
    accuracy_score: float

class WordResult(BaseModel):
    word: str
    accuracy_score: float
    error_type: str   # None | Omission | Insertion | Mispronunciation
    phonemes: list[PhonemeResult]

class ShadowingScoreResponse(BaseModel):
    accuracy_score: float
    fluency_score: float
    completeness_score: float
    pronunciation_score: float
    words: list[WordResult]
    recognized_text: str
    feedback: str