"""Where earshot listens. Add a source by subclassing Source and registering it here."""

from earshot.sources.base import Source
from earshot.sources.bluesky import BlueskySource
from earshot.sources.hackernews import HackerNewsSource
from earshot.sources.reddit import RedditSource
from earshot.sources.reddit_comments import RedditCommentsSource
from earshot.sources.youtube import YouTubeSource

REGISTRY: dict[str, type[Source]] = {s.name: s for s in (RedditSource, RedditCommentsSource, BlueskySource, HackerNewsSource, YouTubeSource)}

__all__ = ["Source", "REGISTRY"]
