"""Reddit: the official OAuth Data API when you have approved credentials, else the Arctic Shift archive.

With credentials (an app-only token from a "script" app) it searches sitewide for each query and reads the
watched subreddits. Since November 2025 Reddit approves API access case by case, so without credentials it
reads the watched subreddits' newest posts from Arctic Shift (https://github.com/ArthurHeitmann/arctic_shift),
a free community archive that keeps up with Reddit within minutes. Arctic Shift has no sitewide search, and
it is run by a volunteer: earshot asks it for little and spaces its requests.

The OAuth part is adapted from Harken (MIT, https://github.com/VladUZH/harken).
"""

from __future__ import annotations

import time
from contextlib import nullcontext
from datetime import datetime

from earshot.models import Mention
from earshot.sources.base import Source, from_epoch

_TOKEN = "https://www.reddit.com/api/v1/access_token"
_OAUTH = "https://oauth.reddit.com"
_ARCTIC = "https://arctic-shift.photon-reddit.com/api/posts/search"
_ARCTIC_FIELDS = "id,title,selftext,created_utc,author,score,subreddit"  # no permalink field: built from id


class RedditSource(Source):
    name = "reddit"
    label = "Reddit"
    backoff = (10, 30)  # seconds to wait before each retry when Arctic Shift asks us to slow down

    def __init__(self, client_id=None, client_secret=None, subreddits=(), sitewide=True, archive=True, **options):
        super().__init__(**options)
        self.archive = archive  # fall back to Arctic Shift without credentials
        self.client_id, self.client_secret = client_id, client_secret
        self.subreddits, self.sitewide = list(subreddits), sitewide
        self._token: str | None = None

    @property
    def official(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def missing(self):
        if not self.official and not (self.archive and self.subreddits):
            return "Reddit needs EARSHOT_REDDIT_CLIENT_ID and EARSHOT_REDDIT_CLIENT_SECRET (or watched subreddits with archive = true)"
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
        if not self.sitewide or not self.official:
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
        self.listing_errors: list[str] = []
        with (nullcontext(client) if client else self._client()) as c:
            if self.official:
                self._auth(c)
            for i, sub in enumerate(self.subreddits):
                try:
                    if self.official:
                        rows = self._get(c, f"/r/{sub}/new", {"limit": min(limit, 100)})
                    else:
                        if i and not client:
                            time.sleep(2.0)  # be gentle with a volunteer-run service
                        rows = self._archive(c, sub, since, limit)
                except Exception as e:  # one subreddit failing shouldn't lose the rest
                    self.listing_errors.append(f"r/{sub}: {e}")
                    continue
                for d in rows:
                    if (d.get("selftext") or "").strip() in ("[removed]", "[deleted]"):
                        continue
                    m = _mention(d, f"r/{sub} new")
                    if since and m.created_at <= since:
                        continue
                    if hints and not any(h in m.content.lower() for h in hints):
                        continue
                    out[m.id] = m
        return list(out.values())


    def _archive(self, c, sub: str, since: datetime | None, limit: int) -> list[dict]:
        params = {"subreddit": sub, "limit": min(limit, 100), "sort": "desc", "fields": _ARCTIC_FIELDS}
        if since:
            params["after"] = int(since.timestamp())
        resp = c.get(_ARCTIC, params=params)
        for wait in self.backoff:  # 422 "Timeout. Maybe slow down a bit", or 429: back off and try again
            if resp.status_code not in (422, 429, 503):
                break
            time.sleep(wait)
            resp = c.get(_ARCTIC, params=params)
        try:
            body = resp.json()
        except ValueError:
            resp.raise_for_status()
            raise
        if body.get("error") or resp.is_error:
            raise RuntimeError(f"Arctic Shift {resp.status_code}: {body.get('error')}")
        rows = body.get("data") or []
        for d in rows:
            if d.get("id") and not d.get("permalink"):
                d["permalink"] = f"/r/{d.get('subreddit') or sub}/comments/{d['id']}/"
        return rows


def _mention(d: dict, query: str) -> Mention:
    permalink = d.get("permalink")
    return Mention(
        source="reddit", query=query, community=f"r/{d['subreddit']}" if d.get("subreddit") else None,
        author=d.get("author"), title=d.get("title") or None, text=d.get("selftext") or "",
        url=f"https://www.reddit.com{permalink}" if permalink else d.get("url"),
        created_at=from_epoch(d.get("created_utc")), points=d.get("score"),
    )
