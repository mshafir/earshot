"""What flows through earshot: a Mention found by a source.

Adapted from Harken's Mention (MIT, https://github.com/VladUZH/harken).
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from pydantic import BaseModel, field_validator


class Mention(BaseModel):
    """One thing someone said somewhere that matched a query."""

    id: str = ""
    source: str  # "reddit", "bluesky", "hackernews", "youtube"
    query: str
    community: str | None = None  # subreddit, YouTube video title, ...
    author: str | None = None
    title: str | None = None
    text: str = ""
    url: str | None = None
    context: str | None = None  # what it is replying to, when it is a reply
    created_at: datetime
    points: int | None = None

    @field_validator("created_at")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)

    def model_post_init(self, __context) -> None:
        if not self.id:
            basis = self.url or f"{self.source}:{self.author}:{self.content[:200]}"
            self.id = hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]

    @property
    def content(self) -> str:
        return "\n".join(p for p in (self.title, self.text) if p).strip()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
