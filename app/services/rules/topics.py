from app.services.models.settings import Topic

OTHER = Topic(id="other", description="Nothing above fits, or the purpose is unclear", hints=[])


def with_other(topics: list[Topic]) -> list[Topic]:
    """The configured topics, then `other` for files none of them fit."""
    return [*topics, OTHER]
