"""Reddit via its OAuth Data API (an app-only token from a "script" app).

Searches sitewide and/or inside listed subreddits. Adapted from Harken
(MIT, https://github.com/VladUZH/harken).
"""

from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime

from earshot.models import Mention
from earshot.sources.base import Source, from_epoch

_TOKEN = "https://www.reddit.com/api/v1/access_token"
_OAUTH = "https://oauth.reddit.com"


class RedditSource(Source):
    name = "reddit"
    label = "Reddit"

    def __init__(self, client_id=None, client_secret=None, subreddits=(), sitewide=True, **options):
        super().__init__(**options)
        self.client_id, self.client_secret = client_id, client_secret
        self.subreddits, self.sitewide = list(subreddits), sitewide
        self._token: str | None = None

    def missing(self):
        if not (self.client_id and self.client_secret):
            return "Reddit needs EARSHOT_REDDIT_CLIENT_ID and EARSHOT_REDDIT_CLIENT_SECRET"
        return None

    def _auth(self, c) -> None:
        if not self._token:
            if not (self.client_id and self.client_secret):
                raise RuntimeError("Reddit needs EARSHOT_REDDIT_CLIENT_ID and EARSHOT_REDDIT_CLIENT_SECRET")
            resp = c.post(_TOKEN, auth=(self.client_id, self.client_secret), data={"grant_type": "client_credentials"})
            resp.raise_for_status()
            self._token = resp.json().get("access_token")
            if not self._token:
                raise RuntimeError("Reddit's token response had no access_token")
        c.headers["Authorization"] = f"Bearer {self._token}"

    def _get(self, c, path: str, params: dict) -> list[dict]:
        resp = c.get(_OAUTH + path, params=params)
        if resp.status_code == 401:  # token expired: mint a new one once
            self._token = None
            self._auth(c)
            resp = c.get(_OAUTH + path, params=params)
        resp.raise_for_status()
        return [ch.get("data", {}) for ch in resp.json().get("data", {}).get("children", [])]

    def fetch(self, query, *, since: datetime | None = None, limit=50, client=None):
        """Sitewide search for one query (the watched subreddits are read by ``fetch_listing``)."""
        if not self.sitewide:
            return []
        with (nullcontext(client) if client else self._client()) as c:
            self._auth(c)
            rows = self._get(c, "/search", {"q": query, "limit": min(limit, 100), "sort": "new", "t": "week", "type": "link"})
        out = [_mention(d, query) for d in rows]
        return [m for m in out if not since or m.created_at > since]

    def fetch_listing(self, *, since: datetime | None = None, hints=(), limit=50, client=None):
        """The newest posts of each watched subreddit, once per check. With ``hints``, only posts that
        contain one of those words or phrases are kept."""
        hints = [h.lower() for h in hints]
        out: dict[str, Mention] = {}
        with (nullcontext(client) if client else self._client()) as c:
            self._auth(c)
            for sub in self.subreddits:
                for d in self._get(c, f"/r/{sub}/new", {"limit": min(limit, 100)}):
                    m = _mention(d, f"r/{sub} new")
                    if since and m.created_at <= since:
                        continue
                    if hints and not any(h in m.content.lower() for h in hints):
                        continue
                    out[m.id] = m
        return list(out.values())


def _mention(d: dict, query: str) -> Mention:
    permalink = d.get("permalink")
    return Mention(
        source="reddit", query=query, community=f"r/{d['subreddit']}" if d.get("subreddit") else None,
        author=d.get("author"), title=d.get("title") or None, text=d.get("selftext") or "",
        url=f"https://www.reddit.com{permalink}" if permalink else d.get("url"),
        created_at=from_epoch(d.get("created_utc")), points=d.get("score"),
    )
