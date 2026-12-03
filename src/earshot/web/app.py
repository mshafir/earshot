"""The dashboard: an inbox of matches with their drafts and clips. Nothing here ever posts anywhere."""

from __future__ import annotations

import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from earshot.engine import Engine
from earshot.store import loads, now

HERE = Path(__file__).parent

VIEWS = {
    "inbox": ["ready", "drafting"],
    "maybe": ["low"],
    "done": ["posted", "skipped"],
    "errors": ["error"],
    "filtered": ["filtered", "scoring"],
}


class Manual(BaseModel):
    url: str
    text: str
    title: str | None = None
    community: str | None = None


class Action(BaseModel):
    action: str  # posted | skipped | redraft | clip | reopen | draft
    text: str | None = None


def create_app(engine: Engine) -> FastAPI:
    app = FastAPI(title="earshot", docs_url=None, redoc_url=None)
    store, cfg = engine.store, engine.cfg

    def profile_or_404(slug: str):
        p = cfg.profile(slug)
        if not p:
            raise HTTPException(404, "no such profile")
        return p

    def shape(m: dict) -> dict:
        m = dict(m)
        m["draft_json"] = loads(m.get("draft_json"))
        m["clip_request"] = loads(m.get("clip_request"))
        if m.get("clip_path"):
            m["clip_url"] = f"clips/{m['profile']}/{m['clip_path']}"  # relative: the dashboard may sit under a path
        return m

    @app.get("/", response_class=HTMLResponse)
    def index():
        return (HERE / "index.html").read_text()

    @app.get("/api/state")
    def state():
        return {
            "profiles": [{"slug": p.slug, "name": p.name, "threshold": p.threshold, "notify": p.notify_threshold,
                          "links": p.links, "counts": store.counts(p.slug)} for p in cfg.profiles],
            "sources": store.source_states(),
            "scoring_error": engine.scoring_error,
        }

    @app.get("/api/matches")
    def matches(profile: str | None = None, view: str = "inbox", limit: int = 200):
        if view not in VIEWS:
            raise HTTPException(400, "unknown view")
        return [shape(m) for m in store.list(profile, VIEWS[view], limit=min(limit, 1000))]

    @app.post("/api/matches/{slug}/{id}")
    def act(slug: str, id: str, body: Action):
        profile = profile_or_404(slug)
        m = store.get(slug, id)
        if not m:
            raise HTTPException(404, "no such match")
        a = body.action
        if a == "draft":  # save your edits to the draft
            store.update(slug, id, draft=(body.text or "").strip())
        elif a == "posted":
            store.update(slug, id, status="posted", decided_at=now(), posted_text=(body.text or m.get("draft") or "").strip())
        elif a == "skipped":
            store.update(slug, id, status="skipped", decided_at=now())
        elif a == "reopen":
            store.update(slug, id, status="ready" if m.get("draft") else "low", decided_at=None)
        elif a == "redraft":
            store.update(slug, id, status="drafting", error=None)
            engine.wake.set()
        elif a == "clip":
            if not m.get("clip_request"):
                raise HTTPException(400, "this draft did not suggest a clip; redraft or pick tags")
            store.update(slug, id, clip_status="queued", clip_error=None, decided_at=m.get("decided_at") or now())
            engine.wake.set()
        elif a == "cliptags":  # set the clip request yourself: "tag1,tag2 | 9:16 | 10 | caption"
            from earshot.claude_runner import clean_clip_request
            import json
            parts = [x.strip() for x in (body.text or "").split("|")]
            raw = {"tags": [t.strip() for t in parts[0].split(",") if t.strip()],
                   "aspect": parts[1] if len(parts) > 1 else "9:16",
                   "seconds": parts[2] if len(parts) > 2 else 10, "caption": parts[3] if len(parts) > 3 else ""}
            req = clean_clip_request(profile, raw, id)
            if not req:
                raise HTTPException(400, f"no known tags; use: {', '.join(profile.clip_tags)}")
            store.update(slug, id, clip_request=json.dumps(req))
        else:
            raise HTTPException(400, "unknown action")
        return shape(store.get(slug, id))

    @app.post("/api/profiles/{slug}/manual")
    def add_manual(slug: str, body: Manual):
        """A thread you found yourself (say on Reddit, which needs approved API access): draft it straight away."""
        from urllib.parse import urlparse
        from earshot.models import Mention, utcnow
        profile_or_404(slug)
        host = urlparse(body.url).netloc.lower()
        source = next((n for k, n in [("reddit", "reddit"), ("bsky", "bluesky"), ("ycombinator", "hackernews"),
                                       ("youtube", "youtube"), ("youtu.be", "youtube")] if k in host), host or "web")
        community = body.community
        if not community and source == "reddit" and "/r/" in body.url:
            community = "r/" + body.url.split("/r/")[1].split("/")[0]
        m = Mention(source=source, query="added by hand", community=community, title=body.title or None,
                    text=body.text.strip()[:8000], url=body.url.strip(), created_at=utcnow())
        store.add(slug, m, "drafting")
        store.update(slug, m.id, status="drafting", score_reason="Added by hand", error=None)
        engine.wake.set()
        return shape(store.get(slug, m.id))

    @app.get("/api/profiles/{slug}/tags")
    def tags(slug: str):
        return profile_or_404(slug).clip_tags

    @app.post("/api/poll")
    def poll_now():
        def go():
            engine.poll(force=True)
            engine.score_pending()
        threading.Thread(target=go, daemon=True).start()
        return {"ok": True}

    @app.get("/clips/{slug}/{path:path}")
    def clip_file(slug: str, path: str):
        base = profile_or_404(slug).clip_dir.resolve()
        f = (base / path).resolve()
        if not f.is_relative_to(base) or not f.is_file():
            raise HTTPException(404)
        return FileResponse(f)

    return app
