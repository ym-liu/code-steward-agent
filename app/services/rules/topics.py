import re
from collections import Counter

from app.services.models.library import TopicSource
from app.services.models.settings import Topic

OTHER = Topic(id="other", description="Nothing above fits, or the purpose is unclear", hints=[])
WORD = re.compile(r"[a-z0-9]+")


def with_other(topics: list[Topic]) -> list[Topic]:
    """The configured topics, then `other` for files none of them fit."""
    return [*topics, OTHER]


def find_words(text: str) -> list[str]:
    """Lowercase words, split at anything but letters and digits: `run_report.bat` is run, report, bat."""
    return WORD.findall(text.lower())


def choose_topic(ai_topics: list[str], words: list[str], topics: list[Topic]) -> tuple[str, TopicSource]:
    """The most common topic in the AI's answers, else the topic with the most hints in `words`, else `other`.

    AI answers of `other` don't count, so hints can still find a topic. Ties go to the topic listed first.
    """
    ai_votes = Counter(ai_topics)
    best = max(topics, key=lambda topic: ai_votes[topic.id], default=None)
    if best is not None and ai_votes[best.id] > 0:
        return best.id, TopicSource.AI

    word_counts = Counter(words)
    hint_votes = {topic.id: sum(word_counts[hint] for hint in topic.hints) for topic in topics}
    best = max(topics, key=lambda topic: hint_votes[topic.id], default=None)
    if best is not None and hint_votes[best.id] > 0:
        return best.id, TopicSource.HINTS
    return OTHER.id, TopicSource.NOTHING
