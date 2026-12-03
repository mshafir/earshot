"""earshot's own config (earshot.toml) and the product profiles it points at."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


def _path(p: str | Path, base: Path | None = None) -> Path:
    p = Path(os.path.expanduser(str(p)))
    return p if p.is_absolute() or base is None else (base / p)


@dataclass
class SourceConfig:
    name: str
    enabled: bool = True
    every_minutes: int = 15
    queries: list[str] | None = None  # overrides the profile's keywords for this source
    options: dict = field(default_factory=dict)


@dataclass
class Profile:
    """One product to listen for: what it is, what to look for, how to reply."""

    name: str
    slug: str
    repo: Path
    skill: str
    clip_dir: Path
    clip_tags: list[str]
    threshold: int
    notify_threshold: int
    about: str
    good_thread: str
    bad_thread: str
    voice: str
    links: dict[str, str]
    include: list[str]
    exclude: list[str]
    hints: list[str]
    sources: dict[str, SourceConfig]
    max_age_days: int = 7

    @classmethod
    def load(cls, path: str | Path) -> "Profile":
        path = _path(path)
        data = tomllib.loads(path.read_text())
        p, kw = data.get("profile", {}), data.get("keywords", {})
        repo = _path(p.get("repo", path.parent), path.parent)
        sources = {}
        for name, s in (data.get("sources") or {}).items():
            s = dict(s)
            sources[name] = SourceConfig(
                name=name, enabled=s.pop("enabled", True), every_minutes=int(s.pop("every_minutes", 15)),
                queries=s.pop("queries", None), options=s,
            )
        name = p.get("name", path.stem)
        return cls(
            name=name, slug=p.get("slug") or "".join(ch for ch in name.lower() if ch.isalnum() or ch == "-"),
            repo=repo, skill=p.get("skill", "promo-reply"), clip_dir=_path(p.get("clip_dir", "promo/clips"), repo),
            clip_tags=list(p.get("clip_tags", [])), threshold=int(p.get("threshold", 7)),
            notify_threshold=int(p.get("notify_threshold", 8)), about=p.get("about", "").strip(),
            good_thread=p.get("good_thread", "").strip(), bad_thread=p.get("bad_thread", "").strip(),
            voice=p.get("voice", "").strip(), links=dict(p.get("links", {})),
            include=list(kw.get("include", [])), exclude=[w.lower() for w in kw.get("exclude", [])],
            hints=list(kw.get("hints", [])),
            sources=sources, max_age_days=int(p.get("max_age_days", 7)),
        )

    def queries_for(self, source: str) -> list[str]:
        sc = self.sources.get(source)
        return list(sc.queries) if sc and sc.queries else self.include


@dataclass
class Config:
    host: str
    port: int
    data_dir: Path
    desktop_notifications: bool
    scoring_model: str
    claude_command: str
    draft_tools: str
    clip_tools: str
    draft_timeout: int
    clip_timeout: int
    profiles: list[Profile]

    @classmethod
    def load(cls, path: str | Path = "earshot.toml") -> "Config":
        path = _path(path).resolve()
        data = tomllib.loads(path.read_text()) if path.exists() else {}
        base = path.parent
        _load_env(base / ".env")
        srv, sc, cl = data.get("server", {}), data.get("scoring", {}), data.get("claude", {})
        profiles = [Profile.load(_path(p["path"], base)) for p in data.get("profiles", [])]
        return cls(
            host=srv.get("host", "127.0.0.1"), port=int(srv.get("port", 8770)),
            data_dir=_path(srv.get("data_dir", "data"), base),
            desktop_notifications=bool(srv.get("desktop_notifications", True)),
            scoring_model=sc.get("model", "claude-haiku-5-5"),
            claude_command=cl.get("command", "claude"),
            draft_tools=cl.get("draft_tools", "Read,Glob,Grep"),
            clip_tools=cl.get("clip_tools", "Bash,Read,Write,Edit,Glob,Grep"),
            draft_timeout=int(cl.get("draft_timeout", 600)), clip_timeout=int(cl.get("clip_timeout", 1800)),
            profiles=profiles,
        )

    def profile(self, slug: str) -> Profile | None:
        return next((p for p in self.profiles if p.slug == slug), None)


def _load_env(path: Path) -> None:
    """Read KEY=value lines into the environment without overriding what is already set."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip().strip('"').strip("'")
        if v:
            os.environ.setdefault(k.strip(), v)
