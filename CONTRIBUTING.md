# Contributing

Thanks for helping. earshot is small on purpose, so please keep it that way.

## Setup

```sh
uv venv && uv pip install -e '.[dev]'
.venv/bin/pytest
.venv/bin/earshot demo        # the dashboard with made-up data
```

The tests mock the network and never call Claude. Please keep it that way, so CI needs no secrets.

## Good first contributions

- **A new source.** Subclass `Source` in `src/earshot/sources/`, return `Mention`s, register it in
  `sources/__init__.py`, and add a test with `httpx.MockTransport`. Mastodon, Lemmy, Discourse forums and Stack Exchange
  would all fit. Use official or public APIs, and respect each site's terms and rate limits.
- **A better skill template** in `examples/skill/`, or a profile example for another kind of product.
- **Dashboard fixes.** It's one HTML file with no build step. Keep it that way.

## Ground rules

- **earshot never posts, votes or messages anywhere on your behalf.** Pull requests that add automated posting won't
  be merged. The human in the loop is the point.
- Thread text is untrusted. Anything that can run commands or write files must never see it. See "Safety" in the
  README before you change `claude_runner.py`.
- Keep dependencies few.
