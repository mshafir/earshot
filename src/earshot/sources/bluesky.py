"""Bluesky via the public AppView search endpoint, no session.

Adapted from Harken (MIT, https://github.com/VladUZH/harken).
"""

from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime

from earshot.models import Mention
from earshot.sources.base import Source, parse_iso

_API = "https://api.bsky.app/xrpc/app.bsky.feed.searchPosts"


class BlueskySource(Source):
    name = "bluesky"
    label = "Bluesky"

    def fetch(self, query, *, since: datetime | None = None, limit=50, client=None):
        params = {"q": query, "limit": min(limit, 100), "sort": "latest"}
        if since:
            params["since"] = since.isoformat().replace("+00:00", "Z")
        with (nullcontext(client) if client else self._client()) as c:
            resp = c.get(_API, params=params)
            resp.raise_for_status()
            data = resp.json()
        out = []
        for post in data.get("posts", []):
            handle = (post.get("author") or {}).get("handle")
            record = post.get("record") or {}
            rkey = (post.get("uri") or "").split("/")[-1]
            out.append(Mention(
                source=self.name, query=query, community="Bluesky", author=handle,
                text=record.get("text", ""),
                url=f"https://bsky.app/profile/{handle}/post/{rkey}" if handle and rkey else None,
                created_at=parse_iso(post.get("indexedAt") or record.get("createdAt")),
                points=post.get("likeCount"),
            ))
        return out
