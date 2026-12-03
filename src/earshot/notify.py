"""Desktop notifications on the machine earshot runs on (macOS). The dashboard adds browser ones."""

from __future__ import annotations

import platform
import subprocess


def desktop(title: str, body: str) -> None:
    if platform.system() != "Darwin":
        return
    q = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')[:200]
    try:
        subprocess.run(["osascript", "-e", f'display notification "{q(body)}" with title "{q(title)}"'],
                       timeout=10, capture_output=True)
    except (OSError, subprocess.TimeoutExpired):
        pass
