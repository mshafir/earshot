"""`earshot demo`: the dashboard with made-up matches, so you can see what earshot does before setting anything up.

Nothing is fetched, scored or drafted: no keys, no network, no Claude. The data lives in a temporary folder.
"""

from __future__ import annotations

import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from earshot.config import Config, Profile
from earshot.models import Mention
from earshot.store import Store, now

ROOT = Path(__file__).resolve().parents[2]

SAMPLES = [
    dict(source="reddit", community="r/productivity", author="sleepy_owl", hours=1, score=9, intent="asking_for_recommendation",
         title="Simple pomodoro app for iPhone? Everything I try wants a subscription",
         text="I just want 25 minutes, a break, and a widget on my home screen. No account, no streaks, no upsell. Does that exist?",
         reason="Asks for exactly what the product is: a free, simple iPhone pomodoro timer with a widget.",
         angle="Name two or three options and be clear which one you made.",
         draft="Honestly the built-in Clock app timer gets you 80% of the way if you just want 25/5. If you want a widget, "
               "Pebble Timer does exactly that (full disclosure, I made it): free, no account, no ads, the timer lives on "
               "your home screen and your watch. Flora and Forest are good too if a bit of gamification helps.",
         clip={"tags": ["widget", "focus-session"], "aspect": "9:16", "seconds": 8, "caption": "25 minutes, one tap"},
         why="A direct request with no rules against recommending your own app in replies; disclosed and offers alternatives."),
    dict(source="bluesky", community="Bluesky", author="maya.bsky.social", hours=3, score=8, intent="sharing_struggle",
         text="Week three of trying to study for the bar with my phone in the same room. It is not going well. Tips welcome.",
         reason="Struggling to focus and asking for tips; a timer that lives on the lock screen is relevant.",
         angle="Lead with the phone-in-another-room tip; mention the app lightly.",
         draft="Phone in another room is the real fix 😅 When I can't, a 25-min timer on the lock screen helps me not open "
               "anything else. I made a tiny free one, Pebble Timer, if you want it.",
         clip=None, why="Short, friendly, under 300 characters, tip first."),
    dict(source="hackernews", community="Hacker News", author="deepwork_fan", hours=6, score=7, intent="discussing_topic",
         title="Ask HN: How do you protect deep work time?",
         text="Curious what people use: calendar blocks, timers, blockers, or just discipline?",
         reason="On-topic discussion; a short technical note about building a timer could add something.",
         angle="Share how you actually work; no sales tone.",
         draft="Calendar blocks plus a dumb timer. I built mine (an iOS widget, Pebble Timer) because I wanted it to start "
               "from the lock screen without opening an app; that one tap turned out to matter more than any blocker.",
         clip=None, why="HN: plain and first-person, the product is incidental."),
    dict(source="youtube", community="I tried 10 productivity apps", author="Jordan K", hours=20, score=5, intent="discussing_topic",
         text="the pomodoro one at 6:12 was nice but $5/month for a timer is wild",
         reason="Complains about a paid timer; a free one is relevant, but this is a reaction comment.",
         angle="", draft=None, clip=None, why=None, status="low"),
]


def run(host: str = "127.0.0.1", port: int = 8771) -> None:
    import uvicorn
    from earshot.engine import Engine
    from earshot.web.app import create_app

    tmp = Path(tempfile.mkdtemp(prefix="earshot-demo-"))
    profile = Profile.load(ROOT / "profiles/example.toml")
    profile.repo, profile.clip_dir = tmp, tmp / "clips"
    cfg = Config.load(tmp / "none.toml")
    cfg.profiles, cfg.data_dir, cfg.desktop_notifications = [profile], tmp, False
    store = Store(tmp / "demo.db")
    seed(store, profile)
    engine = Engine(cfg, store)  # not started: the demo never polls, scores or drafts
    print(f"earshot demo on http://{host}:{port} (made-up data in {tmp})", flush=True)
    uvicorn.run(create_app(engine), host=host, port=port, log_level="warning")


def seed(store: Store, profile: Profile) -> None:
    t = datetime.now(timezone.utc)
    for i, s in enumerate(SAMPLES):
        m = Mention(source=s["source"], query="demo", community=s["community"], author=s["author"], title=s.get("title"),
                    text=s["text"], url=f"https://example.com/demo/{i}", created_at=t - timedelta(hours=s["hours"]))
        status = s.get("status", "ready")
        store.add(profile.slug, m, status)
        draft_json = {"reply": s["draft"], "mention_game": True, "rules_note": None, "clip": s["clip"], "why": s["why"]} if s["draft"] else None
        req = {"match_id": m.id, **s["clip"]} if s["clip"] else None
        store.update(profile.slug, m.id, status=status, score=s["score"], intent=s["intent"], score_reason=s["reason"],
                     angle=s["angle"] or None, draft=s["draft"], draft_json=json.dumps(draft_json) if draft_json else None,
                     clip_request=json.dumps(req) if req else None)
    store.ran(profile.slug, "reddit"); store.ran(profile.slug, "bluesky"); store.ran(profile.slug, "hackernews")
