"""earshot's command line.

  earshot demo               the dashboard with made-up matches: see it before setting anything up
  earshot serve              the dashboard, the listener and the drafter, all in one process
  earshot poll               check every source once now, score what is new, and print the strong matches
  earshot draft <profile> <id>   draft one match now (prints the JSON)
  earshot launchd install    run `earshot serve` at login on macOS (launchd), restarting it if it stops
  earshot launchd uninstall
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

from earshot.config import Config
from earshot.store import Store

LABEL = "com.earshot.serve"


def _setup(args) -> tuple[Config, Store]:
    cfg = Config.load(args.config)
    if not cfg.profiles:
        sys.exit(f"No profiles in {args.config}. Copy earshot.example.toml to earshot.toml and point it at a profile.")
    return cfg, Store(cfg.data_dir / "earshot.db")


def cmd_serve(args) -> None:
    import uvicorn
    from earshot.engine import Engine
    from earshot.web.app import create_app

    cfg, store = _setup(args)
    engine = Engine(cfg, store)
    engine.start()
    print(f"earshot on http://{cfg.host}:{cfg.port}  ({', '.join(p.name for p in cfg.profiles)})", flush=True)
    uvicorn.run(create_app(engine), host=cfg.host, port=cfg.port, log_level="warning")


def cmd_demo(args) -> None:
    from earshot import demo
    demo.run(port=args.port)


def cmd_poll(args) -> None:
    from earshot.engine import Engine

    cfg, store = _setup(args)
    engine = Engine(cfg, store)
    n = engine.poll(force=True)
    print(f"{n} new mentions")
    for s in store.source_states():
        if s.get("last_error"):
            print(f"  {s['profile']}/{s['source']}: {s['last_error'][:300]}")
    if args.no_score:
        return
    scored = engine.score_pending()
    print(f"{scored} scored")
    for p in cfg.profiles:
        for m in store.list(p.slug, ["drafting", "ready"], limit=args.top):
            print(f"  {m['score']:>2}/10 [{m['source']}] {m.get('community') or ''}: {(m.get('title') or m.get('text') or '')[:90]}")
            print(f"        {m['url']}\n        {m.get('score_reason')}")


def cmd_draft(args) -> None:
    from earshot.engine import Engine

    cfg, store = _setup(args)
    profile, m = cfg.profile(args.profile), store.get(args.profile, args.id)
    if not profile or not m:
        sys.exit("no such profile or match")
    Engine(cfg, store).draft_one(profile, m)
    print(json.dumps(store.get(args.profile, args.id), indent=1, default=str))


def cmd_launchd(args) -> None:
    plist = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
    if args.action == "uninstall":
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(plist)], capture_output=True)
        plist.unlink(missing_ok=True)
        print("removed")
        return
    config = Path(args.config).resolve()
    exe = shutil.which("earshot") or sys.argv[0]
    logs = config.parent / "data"
    logs.mkdir(exist_ok=True)
    claude = shutil.which("claude")
    path = os.pathsep.join(dict.fromkeys(
        [str(Path(exe).parent)] + ([str(Path(claude).parent)] if claude else [])
        + ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]))
    plist.parent.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps({
        "Label": LABEL,
        "ProgramArguments": [str(Path(exe).resolve()), "--config", str(config), "serve"],
        "WorkingDirectory": str(config.parent),
        "EnvironmentVariables": {"PATH": path, "HOME": str(Path.home())},
        "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 30,
        "StandardOutPath": str(logs / "earshot.log"), "StandardErrorPath": str(logs / "earshot.log"),
    }))
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(plist)], capture_output=True)
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)], check=True)
    print(f"installed {plist}; logs in {logs / 'earshot.log'}")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="earshot", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="earshot.toml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve").set_defaults(fn=cmd_serve)
    p = sub.add_parser("demo"); p.add_argument("--port", type=int, default=8771); p.set_defaults(fn=cmd_demo)
    p = sub.add_parser("poll"); p.add_argument("--no-score", action="store_true"); p.add_argument("--top", type=int, default=15); p.set_defaults(fn=cmd_poll)
    p = sub.add_parser("draft"); p.add_argument("profile"); p.add_argument("id"); p.set_defaults(fn=cmd_draft)
    p = sub.add_parser("launchd"); p.add_argument("action", choices=["install", "uninstall"]); p.set_defaults(fn=cmd_launchd)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    args.fn(args)


if __name__ == "__main__":
    main()
