"""The loop: poll the sources, score what is new, draft replies for strong matches, make clips on request."""

from __future__ import annotations

import logging

import anthropic
import threading
import time
import json
from datetime import datetime, timedelta, timezone

from earshot import claude_runner, notify
from earshot.config import Config, Profile
from earshot.score import Scorer, prefilter
from earshot.sources import REGISTRY
from earshot.store import Store, loads, now

log = logging.getLogger("earshot")

ENV = {
    "reddit": {"client_id": "EARSHOT_REDDIT_CLIENT_ID", "client_secret": "EARSHOT_REDDIT_CLIENT_SECRET"},
    "youtube": {"api_key": "EARSHOT_YOUTUBE_API_KEY"},
}


def make_source(name: str, options: dict):
    import os
    cls = REGISTRY[name]
    creds = {k: os.environ.get(v) for k, v in ENV.get(name, {}).items()}
    return cls(**creds, **options)


class Engine:
    def __init__(self, cfg: Config, store: Store, scorer: Scorer | None = None):
        self.cfg, self.store = cfg, store
        self.scorer = scorer
        self.scoring_error: str | None = None
        self.wake = threading.Event()
        self.stop = threading.Event()

    def _scorer(self) -> Scorer:
        if self.scorer is None:
            self.scorer = Scorer(self.cfg.scoring_model)
        return self.scorer

    # -- listening -------------------------------------------------------------
    def poll(self, force: bool = False) -> int:
        """Run every source that is due. Returns how many new mentions were stored."""
        found = 0
        for profile in self.cfg.profiles:
            for name, sc in profile.sources.items():
                if not sc.enabled or name not in REGISTRY:
                    continue
                last = self.store.last_run(profile.slug, name)
                if not force and last and datetime.now(timezone.utc) - last < timedelta(minutes=sc.every_minutes):
                    continue
                found += self._poll_source(profile, name, sc, last)
        return found

    def _poll_source(self, profile: Profile, name: str, sc, last) -> int:
        since = last - timedelta(minutes=5) if last else datetime.now(timezone.utc) - timedelta(days=2)
        new, errors = 0, []
        try:
            src = make_source(name, sc.options)
            if src.missing():
                raise RuntimeError(src.missing())
        except Exception as e:  # bad or missing config: record and move on
            self.store.ran(profile.slug, name, str(e))
            return 0
        for q in profile.queries_for(name):
            try:
                for m in src.fetch(q, since=since):
                    if self.store.add(profile.slug, m, "scoring"):
                        new += 1
            except Exception as e:
                errors.append(f"{q}: {e}")
                log.warning("%s %s %r failed: %s", profile.slug, name, q, e)
        if hasattr(src, "fetch_listing"):
            try:
                for m in src.fetch_listing(since=since, hints=profile.hints):
                    if self.store.add(profile.slug, m, "scoring"):
                        new += 1
                errors += getattr(src, "listing_errors", [])
            except Exception as e:
                errors.append(f"listing: {e}")
                log.warning("%s %s listing failed: %s", profile.slug, name, e)
        errors += getattr(src, "errors", [])
        self.store.ran(profile.slug, name, "; ".join(errors)[:1000] or None)
        if new:
            log.info("%s %s: %d new", profile.slug, name, new)
            self.wake.set()
        return new

    # -- scoring ---------------------------------------------------------------
    def score_pending(self) -> int:
        done = 0
        for profile in self.cfg.profiles:
            pending = self.store.with_status("scoring", profile.slug)
            if not pending:
                continue
            decisions = self.store.decisions(profile.slug)
            for m in pending:
                if self.stop.is_set():
                    return done
                why = prefilter(profile, m)
                if why:
                    self.store.update(profile.slug, m["id"], status="filtered", score_reason=why)
                    continue
                try:
                    s = self._scorer().score(profile, m, decisions)
                except anthropic.BadRequestError as e:  # this post's problem: park it
                    self.store.update(profile.slug, m["id"], status="error", error=f"scoring: {e}"[:1000])
                    continue
                except Exception as e:  # sign-in, network, credits: keep the queue and try again next pass
                    if self.scoring_error != str(e):
                        log.warning("scoring paused: %s", e)
                    self.scoring_error = str(e)[:500]
                    return done
                self.scoring_error = None
                status = "drafting" if s.fit >= profile.threshold else "low"
                self.store.update(profile.slug, m["id"], status=status, score=s.fit, intent=s.intent,
                                  score_reason=s.reason, angle=s.angle)
                done += 1
        return done

    # -- drafting and clips (claude -p) ----------------------------------------
    def job_for(self, profile: Profile, m: dict) -> dict:
        decisions = self.store.decisions(profile.slug, 40)
        voice = [d.get("posted_text") or d.get("draft") for d in decisions if d["status"] == "posted"]
        avoid = [" ".join(f"{d.get('title') or ''} {d.get('text') or ''}".split())[:200]
                 for d in decisions if d["status"] == "skipped"]
        return {
            "platform": m["source"], "community": m.get("community"), "url": m.get("url"),
            "author": m.get("author"), "context": m.get("context"), "title": m.get("title"),
            "text": (m.get("text") or "")[:6000], "score": m.get("score"), "score_reason": m.get("score_reason"),
            "angle": m.get("angle"), "voice_examples": [v for v in voice if v][:5], "avoid": avoid[:5],
        }

    def draft_one(self, profile: Profile, m: dict) -> None:
        try:
            out = claude_runner.draft(self.cfg, profile, self.job_for(profile, m))
        except Exception as e:
            log.warning("draft %s failed: %s", m["id"], e)
            self.store.update(profile.slug, m["id"], status="error", error=f"draft: {e}"[:1000])
            return
        req = claude_runner.clean_clip_request(profile, out.get("clip"), m["id"])
        self.store.update(profile.slug, m["id"], status="ready", draft=out["reply"].strip(),
                          draft_json=json.dumps(out), clip_request=json.dumps(req) if req else None, error=None)
        if (m.get("score") or 0) >= profile.notify_threshold and self.cfg.desktop_notifications:
            notify.desktop(f"earshot · {profile.name}", f"{m.get('score')}/10 on {m.get('community') or m['source']}: "
                           f"{(m.get('title') or m.get('text') or '')[:120]}")
            self.store.update(profile.slug, m["id"], notified=1)

    def clip_one(self, profile: Profile, m: dict) -> None:
        req = loads(m.get("clip_request"))
        if not req:
            self.store.update(profile.slug, m["id"], clip_status="error", clip_error="no clip request")
            return
        self.store.update(profile.slug, m["id"], clip_status="making")
        try:
            out = claude_runner.clip(self.cfg, profile, req)
            path = (profile.repo / out["clip"]).resolve()
            if not path.is_file() or not path.is_relative_to(profile.clip_dir.resolve()):
                raise claude_runner.ClaudeError(f"clip file not found in the clip folder: {out['clip']}")
        except Exception as e:
            log.warning("clip %s failed: %s", m["id"], e)
            self.store.update(profile.slug, m["id"], clip_status="error", clip_error=str(e)[:1000])
            return
        self.store.update(profile.slug, m["id"], clip_status="ready", clip_error=None,
                          clip_path=str(path.relative_to(profile.clip_dir.resolve())))

    def work(self) -> bool:
        """Do one queued draft or clip. Returns False when there was nothing to do."""
        for m in self.store.clip_queue():
            profile = self.cfg.profile(m["profile"])
            if profile:
                self.clip_one(profile, m)
                return True
        for profile in self.cfg.profiles:
            queue = sorted(self.store.with_status("drafting", profile.slug), key=lambda r: -(r.get("score") or 0))
            if queue:
                self.draft_one(profile, queue[0])
                return True
        return False

    # -- the threads -------------------------------------------------------------
    def run_listener(self) -> None:
        while not self.stop.is_set():
            try:
                self.poll()
                self.score_pending()
            except Exception:
                log.exception("listener pass failed")
            self.stop.wait(60)

    def run_worker(self) -> None:
        while not self.stop.is_set():
            try:
                busy = self.work()
            except Exception:
                log.exception("worker pass failed")
                busy = False
            if not busy:
                self.wake.wait(30)
                self.wake.clear()

    def start(self) -> None:
        for target in (self.run_listener, self.run_worker):
            threading.Thread(target=target, daemon=True, name=target.__name__).start()
