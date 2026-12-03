"""Reddit comments that mention a phrase, in the watched subreddits, from the Arctic Shift archive.

People rarely open a thread to ask for what you make; they say it in a comment ("is there anything like Ring
Fit on a phone?"). Reddit's own search doesn't cover comments, so this uses Arctic Shift's per-subreddit
comment search (https://github.com/ArthurHeitmann/arctic_shift). Each query is a phrase, searched in each
listed subreddit, with the thread's title and the comment being answered (if any) as context. Big subreddits
can time out there, so keep the list short and the interval long (hourly is plenty).
"""

from __future__ import annotations

import time
from contextlib import nullcontext
from datetime import datetime

from earshot.models import Mention
from earshot.sources.base import Source, from_epoch

_COMMENTS = "https://arctic-shift.photon-reddit.com/api/comments/search"
_COMMENT_IDS = "https://arctic-shift.photon-reddit.com/api/comments/ids"


class RedditCommentsSource(Source):
    name = "reddit_comments"
    label = "Reddit comments"
    backoff = (10, 30)  # seconds to wait before each retry when the archive asks us to slow down
    spacing = 2.0  # seconds between requests: one volunteer runs the archive

    def __init__(self, subreddits=(), limit=25, **options):
        super().__init__(**options)
        self.subreddits, self.limit = list(subreddits), limit
        self.errors: list[str] = []

    def missing(self):
        return None if self.subreddits else "Reddit comments needs a list of subreddits"

    def _get(self, c, url: str, params: dict) -> list[dict]:
        resp = c.get(url, params=params)
        for wait in self.backoff:  # 422 "Timeout. Maybe slow down a bit", 429, 503
            if resp.status_code not in (422, 429, 503):
                break
            time.sleep(wait)
            resp = c.get(url, params=params)
        try:
            body = resp.json()
        except ValueError:
            resp.raise_for_status()
            raise
        if body.get("error") or resp.is_error:
            raise RuntimeError(f"Arctic Shift {resp.status_code}: {body.get('error')}")
        return body.get("data") or []

    def fetch(self, query, *, since: datetime | None = None, limit=50, client=None):
        phrase = query.strip('"').lower()
        found: list[dict] = []
        with (nullcontext(client) if client else self._client()) as c:
            for i, sub in enumerate(self.subreddits):
                if i and self.spacing:
                    time.sleep(self.spacing)
                params = {"subreddit": sub, "body": query, "limit": min(self.limit, 100), "sort": "desc"}  # full records: permalink and link_title can't be requested by name
                if since:
                    params["after"] = int(since.timestamp())
                try:
                    rows = self._get(c, _COMMENTS, params)
                except Exception as e:  # one subreddit failing shouldn't lose the rest
                    self.errors.append(f"r/{sub} {query!r}: {e}")
                    continue
                for d in rows:
                    body = d.get("body") or ""
                    if body.strip() in ("[removed]", "[deleted]") or phrase not in body.lower():
                        continue
                    if since and from_epoch(d.get("created_utc")) <= since:
                        continue
                    found.append(d)
            parents = self._parents(c, found)
        return [_mention(d, query, parents.get(d.get("parent_id", "").removeprefix("t1_"))) for d in found]

    def _parents(self, c, rows: list[dict]) -> dict[str, str]:
        """The comments these reply to, by id, so the scorer and the draft see what was asked."""
        ids = sorted({d["parent_id"][3:] for d in rows if (d.get("parent_id") or "").startswith("t1_")})
        if not ids:
            return {}
        try:
            if self.spacing:
                time.sleep(self.spacing)
            got = self._get(c, _COMMENT_IDS, {"ids": ",".join(ids[:100]), "fields": "id,body"})
        except Exception as e:
            self.errors.append(f"parent comments: {e}")
            return {}
        return {p["id"]: p.get("body") or "" for p in got}


def _mention(d: dict, query: str, parent: str | None) -> Mention:
    context = f"A comment in the thread: {d.get('link_title') or ''}".strip()
    if parent:
        context += f"\nReplying to: {parent[:1200]}"
    permalink = d.get("permalink")
    return Mention(
        source="reddit", query=f"comment: {query}", community=f"r/{d['subreddit']}" if d.get("subreddit") else None,
        author=d.get("author"), title=None, text=d.get("body") or "", context=context,
        url=f"https://www.reddit.com{permalink}" if permalink else None,
        created_at=from_epoch(d.get("created_utc")), points=d.get("score"),
    )
