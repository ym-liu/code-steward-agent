from app.services.models.library import TopicSource
from app.services.models.settings import Topic
from app.services.rules.topics import choose_topic, find_words

TOPICS = [
    Topic(id="machine-learning", description="Models", hints=["torch", "train"]),
    Topic(id="data-processing", description="Data", hints=["csv", "report"]),
]


def test_find_words_splits_names_and_paths():
    assert find_words("Run_Report.bat reports/sales2024.csv") == ["run", "report", "bat", "reports", "sales2024", "csv"]


def test_most_common_ai_topic_wins_over_hints():
    ai_topics = ["data-processing", "machine-learning", "data-processing"]

    assert choose_topic(ai_topics, ["torch"] * 5, TOPICS) == ("data-processing", TopicSource.AI)


def test_ai_answers_of_other_leave_it_to_the_hints():
    assert choose_topic(["other"], find_words("run_report.bat"), TOPICS) == ("data-processing", TopicSource.HINTS)


def test_ties_go_to_the_topic_listed_first():
    assert choose_topic([], ["csv", "train"], TOPICS) == ("machine-learning", TopicSource.HINTS)


def test_no_answer_and_no_hint_is_other():
    assert choose_topic([], ["hello"], TOPICS) == ("other", TopicSource.NOTHING)
