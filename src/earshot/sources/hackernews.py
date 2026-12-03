"""Hacker News via the public Algolia API, no key.

Adapted from Harken (MIT, https://github.com/VladUZH/harken).
"""

from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime

from earshot.models import Mention
from earshot.sources.base import Source, from_epoch, strip_html

_API = "https://hn.algolia.com/api/v1/search_by_date"


class HackerNewsSource(Source):
    name = "hackernews"
    label = "Hacker News"

    def fetch(self, query, *, since: datetime | None = None, limit=50, client=None):
        params = {"query": query, "tags": "(story,comment)", "hitsPerPage": min(limit, 100), "typoTolerance": "false"}
        if since:
            params["numericFilters"] = f"created_at_i>{int(since.timestamp())}"
        with (nullcontext(client) if client else self._client()) as c:
            resp = c.get(_API, params=params)
            resp.raise_for_status()
            data = resp.json()
        out = []
        for hit in data.get("hits", []):
            title = hit.get("title") or hit.get("story_title") or ""
            body = strip_html(hit.get("comment_text") or hit.get("story_text") or "")
            oid = hit.get("objectID")
            is_comment = bool(hit.get("comment_text"))
            out.append(Mention(
                source=self.name, query=query, community="Hacker News",
                author=hit.get("author"), title=title or None, text=body,
                url=f"https://news.ycombinator.com/item?id={oid}" if oid else hit.get("url"),
                context=f"Comment on: {title}" if is_comment and title else None,
                created_at=from_epoch(hit.get("created_at_i")), points=hit.get("points"),
            ))
        return out
