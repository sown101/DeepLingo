"""Plan text available while localized model wording is generated or unavailable."""
from app.modules.learning.domain.study_plan import PlanItemKind

# The order matches the plan item kinds below.
_TEMPLATES = {
    "vi": ("Bạn muốn học gì hôm nay?", "Ôn những mục đã đến hạn để nhớ lâu hơn.",
           "Dùng những gì bạn đã học trong một cuộc trò chuyện.", "Luyện với một đoạn video ngắn.",
           "Ôn lại những từ bạn đã lưu.", "Bắt đầu với một video bạn thích."),
    "en": ("What would you like to study today?", "Review due items to remember them longer.",
           "Use what you have learned in a conversation.", "Practise with a short video excerpt.",
           "Revisit the words you saved.", "Start with a video you like."),
    "zh": ("你今天想学什么？", "复习到期的内容，记得更牢。", "在对话中用一用学过的内容。",
           "选一小段视频来练习。", "再练一练你收藏的词语。", "从一个你喜欢的视频开始。"),
    "ja": ("今日は何を勉強しますか？", "復習の時期が来た項目を確認しましょう。", "学んだことを会話で使ってみましょう。",
           "動画の短い場面で練習しましょう。", "保存した単語をもう一度練習しましょう。", "好きな動画から始めましょう。"),
    "ko": ("오늘은 무엇을 공부할까요?", "복습할 때가 된 항목을 다시 살펴보세요.", "배운 표현을 대화에서 써 보세요.",
           "영상의 짧은 부분을 골라 연습해 보세요.", "저장한 단어를 다시 연습해 보세요.", "좋아하는 영상으로 시작해 보세요."),
    "th": ("วันนี้อยากเรียนอะไร?", "ทบทวนรายการที่ถึงกำหนดเพื่อให้จำได้นานขึ้น",
           "ลองใช้สิ่งที่เรียนมาในการสนทนา", "ฝึกกับคลิปวิดีโอสั้น ๆ",
           "ลองทบทวนคำที่บันทึกไว้", "เริ่มจากวิดีโอที่คุณชอบ"),
    "ar": ("ماذا تريد أن تدرس اليوم؟", "راجع المواد التي حان وقت مراجعتها لتتذكرها مدة أطول.",
           "استخدم ما تعلمته في محادثة.", "تدرّب على مقطع فيديو قصير.",
           "راجع الكلمات التي حفظتها.", "ابدأ بفيديو تحبّه."),
    "hi": ("आज आप क्या पढ़ना चाहेंगे?", "जिन बातों की दोहराई का समय आ गया है, उन्हें फिर से देखें।",
           "जो सीखा है, उसे बातचीत में इस्तेमाल करें।", "वीडियो के एक छोटे हिस्से के साथ अभ्यास करें।",
           "अपने सहेजे हुए शब्दों का फिर से अभ्यास करें।", "अपने पसंदीदा वीडियो से शुरू करें।"),
    "ru": ("Что вы хотите изучить сегодня?", "Повторите материал, который пора освежить в памяти.",
           "Используйте то, что вы выучили, в разговоре.", "Потренируйтесь на коротком отрывке видео.",
           "Повторите сохранённые слова.", "Начните с видео, которое вам нравится."),
}


def plan_wording_templates(support_language: str) -> tuple[str, dict[PlanItemKind, str]]:
    base_language = support_language.split("-", 1)[0]
    intro, *reasons = _TEMPLATES.get(base_language, _TEMPLATES["en"])
    return intro, dict(zip(PlanItemKind, reasons, strict=True))
