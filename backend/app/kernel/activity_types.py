from enum import Enum


class ActivityType(str, Enum):
    WATCH = "watch"
    NOTICE = "notice"
    MCQ = "mcq"
    CLOZE = "cloze"
    DICTATION = "dictation"
    RECALL = "recall"
    TRANSLATION = "translation"
    SENTENCE_BUILD = "sentence_build"
    SPEAKING = "speaking"
    SHADOWING = "shadowing"
    ROLEPLAY = "roleplay"
    REVIEW = "review"
