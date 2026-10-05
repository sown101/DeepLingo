"""Curated "Just A Minute" speaking topics (ADR-014).

Topics are trusted product content. The learner chooses an ID; the backend
resolves the text, so no client-supplied topic text ever reaches a prompt.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class JamTopic:
    id: str
    category: str
    title_en: str
    title_vi: str
    prompt_en: str

    def title(self, support_language_code: str | None) -> str:
        return self.title_vi if (support_language_code or "").startswith("vi") else self.title_en


JAM_TOPICS: tuple[JamTopic, ...] = (
    JamTopic("daily-morning", "daily_life", "Your perfect morning", "Buổi sáng lý tưởng của bạn",
             "Describe your perfect morning, from waking up to leaving home."),
    JamTopic("daily-weekend", "daily_life", "A typical weekend", "Một cuối tuần điển hình",
             "Talk about what you usually do at the weekend and why."),
    JamTopic("daily-home", "daily_life", "Your favourite place at home", "Góc yêu thích trong nhà",
             "Describe your favourite place at home and what you do there."),
    JamTopic("food-dish", "food", "A dish you love", "Món ăn bạn yêu thích",
             "Describe a dish you love: how it tastes, how it is made and when you eat it."),
    JamTopic("food-street", "food", "Street food in your city", "Đồ ăn đường phố nơi bạn sống",
             "Recommend street food in your city to a visitor."),
    JamTopic("travel-trip", "travel", "A memorable trip", "Một chuyến đi đáng nhớ",
             "Tell the story of a trip you will never forget."),
    JamTopic("travel-dream", "travel", "Your dream destination", "Điểm đến mơ ước",
             "Describe a place you dream of visiting and what you would do there."),
    JamTopic("travel-hometown", "travel", "Show a visitor your hometown", "Giới thiệu quê hương bạn",
             "Convince a visitor to spend a day in your hometown."),
    JamTopic("nature-season", "nature", "Your favourite season", "Mùa bạn thích nhất",
             "Describe your favourite season and how it makes you feel."),
    JamTopic("nature-weather", "nature", "Weather and your mood", "Thời tiết và tâm trạng",
             "Explain how the weather changes your mood and your plans."),
    JamTopic("work-job", "work_study", "A job you would love", "Công việc bạn mơ ước",
             "Describe a job you would love to do and the skills it needs."),
    JamTopic("work-learning", "work_study", "How you learn languages", "Cách bạn học ngoại ngữ",
             "Share the methods that help you learn a new language."),
    JamTopic("work-teacher", "work_study", "A teacher who inspired you", "Người thầy truyền cảm hứng",
             "Talk about a teacher who inspired you and what you learned."),
    JamTopic("hobby-free-time", "hobbies", "Your favourite hobby", "Sở thích của bạn",
             "Describe your favourite hobby and how you got started."),
    JamTopic("hobby-film", "hobbies", "A film or series you recommend", "Bộ phim bạn muốn giới thiệu",
             "Recommend a film or series without spoiling the ending."),
    JamTopic("hobby-music", "hobbies", "Music in your life", "Âm nhạc trong cuộc sống",
             "Talk about the music you listen to and when you listen to it."),
    JamTopic("tech-phone", "technology", "Life without your phone", "Một ngày không điện thoại",
             "Imagine a day without your phone. What would change?"),
    JamTopic("tech-ai", "technology", "AI in everyday life", "Trí tuệ nhân tạo hằng ngày",
             "Explain how AI already helps you, and one thing it should never do."),
    JamTopic("memory-childhood", "memories", "A childhood memory", "Một kỷ niệm tuổi thơ",
             "Share a happy memory from your childhood."),
    JamTopic("memory-proud", "memories", "A moment you were proud of", "Khoảnh khắc tự hào",
             "Describe a moment when you felt really proud of yourself."),
    JamTopic("opinion-city", "opinions", "City life or country life?", "Sống ở thành phố hay nông thôn?",
             "Argue for living either in the city or in the countryside."),
    JamTopic("opinion-online", "opinions", "Online or classroom learning?", "Học trực tuyến hay trên lớp?",
             "Compare learning online with learning in a classroom and pick a side."),
    JamTopic("opinion-advice", "opinions", "Advice for your younger self", "Lời khuyên cho chính bạn ngày trước",
             "What advice would you give to yourself ten years ago?"),
    JamTopic("people-friend", "people", "Your best friend", "Người bạn thân nhất",
             "Describe your best friend and why you get along so well."),
)

_BY_ID = {topic.id: topic for topic in JAM_TOPICS}


def find_topic(topic_id: str) -> JamTopic | None:
    return _BY_ID.get(topic_id)
