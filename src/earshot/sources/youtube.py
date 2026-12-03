"""YouTube: finds recent videos for a query, then reads their newest comments.

Comments on the videos that match best are often days or weeks apart, so this looks back ``comment_days``
(default 7) on every pass instead of only since the last one; the store drops the ones it has already seen.
Videos are limited to the last ``video_days`` (default 90). Quote phrases in queries ("ring fit adventure"):
YouTube search is loose otherwise.

The video search is adapted from Harken (MIT, https://github.com/VladUZH/harken).
A search costs 100 of the 10,000 daily quota units, so keep queries few and the
interval long.
"""

from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime, timedelta, timezone

from earshot.models import Mention
from earshot.sources.base import Source, parse_iso, strip_html

_SEARCH = "https://www.googleapis.com/youtube/v3/search"
_COMMENTS = "https://www.googleapis.com/youtube/v3/commentThreads"


class YouTubeSource(Source):
    name = "youtube"
    label = "YouTube"

    def __init__(self, api_key=None, comments_per_video=20, videos=5, comment_days=7, video_days=90, **options):
        super().__init__(**options)
        self.api_key, self.comments_per_video, self.videos = api_key, comments_per_video, videos
        self.comment_days, self.video_days = comment_days, video_days

    def missing(self):
        return None if self.api_key else "YouTube needs EARSHOT_YOUTUBE_API_KEY"

    def fetch(self, query, *, since: datetime | None = None, limit=50, client=None):
        if not self.api_key:
            raise RuntimeError("YouTube needs EARSHOT_YOUTUBE_API_KEY")
        out = []
        with (nullcontext(client) if client else self._client(headers={"X-Goog-Api-Key": self.api_key})) as c:
            now = datetime.now(timezone.utc)
            since = now - timedelta(days=self.comment_days)  # a fixed look-back, not the last poll
            after = (now - timedelta(days=self.video_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
            resp = c.get(_SEARCH, params={"part": "snippet", "q": query, "type": "video", "order": "relevance",
                                          "publishedAfter": after, "maxResults": self.videos})
            resp.raise_for_status()
            for item in resp.json().get("items", []):
                vid = (item.get("id") or {}).get("videoId")
                if not vid:
                    continue
                title = strip_html((item.get("snippet") or {}).get("title", ""))
                r = c.get(_COMMENTS, params={"part": "snippet", "videoId": vid, "order": "time",
                                             "maxResults": self.comments_per_video, "textFormat": "plainText"})
                if r.status_code == 403:  # comments turned off
                    continue
                r.raise_for_status()
                for th in r.json().get("items", []):
                    top = ((th.get("snippet") or {}).get("topLevelComment") or {})
                    s = top.get("snippet") or {}
                    created = parse_iso(s.get("publishedAt"))
                    if since and created <= since:
                        continue
                    out.append(Mention(
                        source=self.name, query=query, community=title, author=s.get("authorDisplayName"),
                        text=s.get("textOriginal") or strip_html(s.get("textDisplay", "")),
                        url=f"https://www.youtube.com/watch?v={vid}&lc={top.get('id')}",
                        context=f"Comment on the video: {title}", created_at=created, points=s.get("likeCount"),
                    ))
        return out
