# earshot

**Find the conversations where your product would actually help, and get a reply and a video clip ready to post yourself.**

You made something. Somewhere right now someone is asking for exactly that. They might want a simple timer app, a game
that gets them moving, or a library that does the thing they're stuck on. earshot finds those threads on Reddit,
Bluesky, Hacker News and YouTube. Claude decides which ones are a real fit and drafts a reply in your voice, inside your
own repo, so it knows your product. A short clip to attach is one click away.

**earshot never posts.** You read the draft, edit it, copy it, and post it yourself, saying you made the thing. That
keeps it honest, and keeps you out of trouble with communities that rightly ban automated self-promotion.

![The earshot dashboard: three matched threads, each with a fit score, the scorer's reasoning, a drafted reply and buttons to copy, make a clip, or mark it posted or skipped](docs/dashboard.png)

*Made-up data from `earshot demo`.*

## What it does

1. **Listens.** It polls Reddit, Bluesky, Hacker News and YouTube comments for your keywords and your watched
   communities, every 15 minutes or on whatever schedule you set.
2. **Filters.** It drops posts that are too old, too short, or that contain excluded words, before spending anything.
3. **Scores.** Claude Haiku rates each post 0–10 for one question: is this a real chance to help someone, where
   mentioning your product would be welcome? Each score comes with a one-line reason and an angle for the reply.
4. **Drafts.** Strong matches go to [Claude Code](https://claude.com/claude-code), run headless **in your product's
   repo** with a skill you write. It reads your docs and your rules and writes the reply for that platform: casual on
   Reddit, under 300 characters on Bluesky, plain on Hacker News. It also flags community rules to check.
5. **Cuts clips.** Press **Make clip** and the same skill reuses a clip it made before, or cuts a new one from your
   footage.
6. **Learns.** Mark matches **Posted** or **Skip**. Your recent decisions become examples in the scoring prompt, and your
   posted replies (with your edits) become voice examples for future drafts.

You review it all on a small local dashboard. Browser and desktop notifications tell you when a strong match lands.

It's inspired by hosted tools like [ParseStream](https://parsestream.com/), and adds what those leave out: drafts and
clips made by an agent working in your codebase.

## Try it in a minute

```sh
git clone https://github.com/mshafir/earshot && cd earshot
uv venv && uv pip install -e .
.venv/bin/earshot demo            # http://127.0.0.1:8771 with made-up matches; no keys, no network
```

## Set it up for your product

You need:

- Python 3.11 or later.
- [Claude Code](https://claude.com/claude-code), signed in, for drafts and clips.
- Access to the Claude API for scoring. The [Anthropic CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)
  sign-in (`ant auth login`) needs no API key. An `ANTHROPIC_API_KEY` also works. Haiku costs pennies a day at this volume.

**1. Write a profile.** It's a TOML file, usually kept in your product's repo. It says what the product is, what a good
and a bad thread look like, your voice, your keywords, where to listen, and the fixed list of clip tags. Start from
[`profiles/example.toml`](profiles/example.toml).

**2. Add the skill to your product's repo.** Copy [`examples/skill/SKILL.md`](examples/skill/SKILL.md) to
`.claude/skills/promo-reply/SKILL.md` and fill in the blanks. If you want clips, add a `promo/clips/index.json` that
lists your footage ([example](examples/skill/index.json)). The skill has two modes, and earshot calls both through
`claude -p`:

| Mode | Gets | Answers with |
| --- | --- | --- |
| draft | `<job>`: the thread, its score and angle, your posted replies as voice examples, your skips as examples to avoid | `{"reply", "mention_game", "rules_note", "clip": null \| {"tags", "aspect", "seconds", "caption"}, "why"}` |
| clip | `<request>`: `match_id`, `tags`, `aspect`, `seconds`, `caption` | `{"clip": "<path in clip_dir>", "reused", "notes"}` |

**3. Configure and run earshot.**

```sh
cp earshot.example.toml earshot.toml      # point [[profiles]] at your profile
cp .env.example .env                      # optional: Reddit or YouTube credentials
ant auth login                            # or put ANTHROPIC_API_KEY in .env
.venv/bin/earshot poll                    # one pass, printed: are your keywords any good?
.venv/bin/earshot serve                   # dashboard, listener and drafter: http://127.0.0.1:8770
.venv/bin/earshot launchd install         # macOS: keep it running and start it at login
```

To use it from your phone, keep earshot bound to localhost and put it on your tailnet, for example with
`tailscale serve --bg --https=8447 http://127.0.0.1:8770`. Browser notifications need the HTTPS this gives you.

## Sources

| Source | Needs | How it listens |
| --- | --- | --- |
| Bluesky | nothing | Public search API, one search per keyword. |
| Hacker News | nothing | Algolia search over stories and comments. |
| Reddit | nothing, or approved API credentials | Without credentials, it reads the newest posts of your watched subreddits from [Arctic Shift](https://github.com/ArthurHeitmann/arctic_shift), a free community archive that stays within minutes of Reddit, and keeps posts containing one of your `hints`. It spaces its requests and backs off when asked, because one volunteer runs the archive. With credentials (`EARSHOT_REDDIT_CLIENT_ID`/`_SECRET`), it uses Reddit's own API and also searches sitewide. Since November 2025, Reddit's [Responsible Builder Policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy) requires approval before any API use. |
| Reddit comments | nothing | Searches the comments of your listed subreddits for each phrase, through Arctic Shift. Reddit's own search doesn't cover comments, and comments are where "anything like X?" usually turns up. Each match comes with the thread's title and the comment it replies to. Comment search is heavy for the archive, so keep the subreddits few and the interval long (`every_minutes = 180`). |
| YouTube | `EARSHOT_YOUTUBE_API_KEY` (free, from the Google Cloud console with the YouTube Data API v3 enabled) | Finds videos from the last 90 days for each query and reads their comments from the last week. Quote phrases (`"ring fit adventure"`): YouTube search is loose. A search costs 100 of the 10,000 daily quota units, so keep a few queries at `every_minutes = 360`. |

**Paste a thread** on the dashboard takes any link plus the post's text and sends it straight to drafting. Use it for
Discord, forums, or a Reddit thread outside your watched subreddits.

Adding a source means subclassing `Source` in [`src/earshot/sources/`](src/earshot/sources) and registering it there.

## Safety

Thread text is untrusted input from the internet, so earshot keeps it away from anything that can act:

- **The draft run** gets only the `Read`, `Glob` and `Grep` tools (`--tools`), no MCP servers (`--strict-mcp-config`),
  and no saved session. Its output must match a JSON schema.
- **The clip run** can run commands, so it never sees the thread. It gets only tags from your profile's fixed
  vocabulary, an aspect ratio from a fixed set, a length between 5 and 30 seconds, and a caption with everything but
  plain text removed.
- **The dashboard** serves files only from inside the profile's `clip_dir`. It has no login, so it binds to localhost by
  default. Put it behind something private, such as a tailnet, never the open internet.

## Good manners

earshot exists to help you join conversations where you're welcome. It isn't for spamming your link into every
thread. The default prompts tell Claude to help first, always disclose that you made the product, use at most one link,
and leave the mention out where a community forbids it. Keep yours that way. Read each community's rules before you
post. That's why earshot leaves the posting to you.

## How it fits together

```
 sources ─▶ prefilter ─▶ Haiku score ─▶ claude -p, draft (read-only) ─▶ dashboard ─▶ you post
 Reddit      age, length,   fit 0-10,                                    │
 Bluesky     excludes       reason,       claude -p, clip (on request) ◀─┘
 HN                         angle         fixed tags, clean caption only
 YouTube                        ▲
                                └── your Posted / Skip decisions
```

The code is small. Read it before you trust it:

| File | What it does |
| --- | --- |
| [`engine.py`](src/earshot/engine.py) | The polling, scoring, drafting and clip loop |
| [`score.py`](src/earshot/score.py) | The Haiku prompt and structured score |
| [`claude_runner.py`](src/earshot/claude_runner.py) | How `claude -p` is called and what it may see |
| [`store.py`](src/earshot/store.py) | SQLite |
| [`web/`](src/earshot/web) | The dashboard: one FastAPI file and one HTML page |

## Status

earshot is young and built for one real product, [Stillbreaker](https://stillbreaker.com), an iPhone RPG you play by
working out. Its profile and skill live in that game's repo. Expect rough edges. Issues and pull requests are welcome:
see [CONTRIBUTING.md](CONTRIBUTING.md).

The source connectors are adapted from [Harken](https://github.com/VladUZH/harken) (MIT); see [NOTICE](NOTICE).
earshot is [MIT licensed](LICENSE).
