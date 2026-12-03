"""Source interface and shared HTTP helper.

Adapted from Harken (MIT, https://github.com/VladUZH/harken).
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone

import httpx

from earshot.models import Mention

USER_AGENT = "earshot/0.1 (+https://github.com/mshafir/earshot)"


class Source:
    """A place to listen. Subclasses set ``name`` and implement ``fetch``."""

    name = "base"
    label = "Base"

    def __init__(self, **options):
        self.options = options

    def missing(self) -> str | None:
        """What configuration is missing, or None when the source can run."""
        return None

    def fetch(self, query: str, *, since: datetime | None = None, limit: int = 50) -> list[Mention]:
        raise NotImplementedError

    def _client(self, **kwargs) -> httpx.Client:
        headers = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
        return httpx.Client(headers=headers, timeout=20.0, **kwargs)


def strip_html(value: str) -> str:
    without_tags = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", html.unescape(without_tags)).strip()


def parse_iso(value: str | None) -> datetime:
    if value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def from_epoch(ts) -> datetime:
    return datetime.fromtimestamp(ts, tz=timezone.utc) if ts else datetime.now(timezone.utc)
