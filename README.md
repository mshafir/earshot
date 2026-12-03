# earshot

Hear where people talk about the thing you make, and get a reply and a clip ready to post yourself.

earshot watches Reddit, Bluesky, Hacker News and YouTube comments for your keywords. Claude Haiku scores each new post
for one thing: is this a real chance to help someone, where mentioning your product would be welcome? Strong matches go to
Claude Code, running headless **inside your product's own repo** with a skill you write. It drafts a reply in your voice
and suggests a short video clip. Press **Make clip** and the same skill cuts it from your footage. You review everything on
a small local dashboard, copy the reply, open the thread, and post it yourself.

**earshot never posts anything.** Most communities ban automated or undisclosed self-promotion, and they're right to.
earshot finds the conversations and does the drafting. You decide, edit and post.

It's inspired by hosted tools like ParseStream, and adds the part those leave out: replies and clips that know your
product, because they're made by an agent working in its codebase.

```
sources ─▶ prefilter ─▶ Haiku score ─▶ claude -p (draft, read-only) ─▶ dashboard ─▶ you post
 Reddit     keywords,     fit 0-10,                                       │
 Bluesky    age,          intent,        claude -p (clip, on request) ◀───┘
 HN         excludes      angle          tags from a fixed vocabulary only
 YouTube
```

## Quick start

```sh
git clone https://github.com/mshafir/earshot && cd earshot
uv venv && uv pip install -e '.[dev]'
cp earshot.example.toml earshot.toml        # point [[profiles]] at your profile
cp .env.example .env                        # Reddit / YouTube credentials, if you have them
ant auth login                              # or set ANTHROPIC_API_KEY in .env, for Haiku scoring
.venv/bin/earshot poll                      # one pass, printed: are the keywords any good?
.venv/bin/earshot serve                     # dashboard on http://127.0.0.1:8770
.venv/bin/earshot launchd install           # macOS: keep it running, start at login
```

Requirements:

- Python 3.11 or later.
- [Claude Code](https://claude.com/claude-code), signed in, for drafts and clips.
- A Claude API credential for scoring. Use `ant auth login` (the [Anthropic CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)) or an API key.

To reach the dashboard from your phone, keep it bound to localhost and put it on your tailnet with
`tailscale serve --bg --https=8447 http://127.0.0.1:8770`. Browser notifications need the HTTPS that this gives you.

## Sources

| Source | Needs | Notes |
| --- | --- | --- |
| Bluesky | nothing | Public search API. |
| Hacker News | nothing | Algolia search. |
| YouTube | `EARSHOT_YOUTUBE_API_KEY` | Finds recent videos for each query, then reads their newest comments. A search costs 100 of the 10,000 daily quota units, so keep a few queries at `every_minutes = 360`. |
| Reddit | nothing, or `EARSHOT_REDDIT_CLIENT_ID` + `EARSHOT_REDDIT_CLIENT_SECRET` | Since November 2025, Reddit's [Responsible Builder Policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy) requires approval before any API use. Without credentials, earshot reads the watched subreddits' newest posts from [Arctic Shift](https://github.com/ArthurHeitmann/arctic_shift), a free community archive that stays within minutes of Reddit. It spaces its requests and backs off when asked, because the archive is run by one volunteer. There's no sitewide search, so list the subreddits you care about. With approved credentials it uses Reddit's own API and also searches sitewide for each query. |

**Paste a thread** takes any link plus the post's text and sends it straight to drafting. This works for anywhere you
read yourself: Discord, forums, or a Reddit thread outside your watched subreddits.

## The product side: a profile and a skill

A profile is a TOML file, usually kept in your product's repo. It says what the product is, what a good thread looks
like, your voice, the keywords, the sources, and the fixed list of clip tags. See [`profiles/example.toml`](profiles/example.toml).

The skill (`.claude/skills/<skill>/SKILL.md` in that repo) has two modes, and earshot calls both with `claude -p`:

- **Draft mode** gets a `<job>`: the thread, its score and angle, your last posted replies as voice examples, and your
  skipped threads as examples to avoid. It answers with JSON:
  `{"reply", "mention_game", "rules_note", "clip": null | {"tags", "aspect", "seconds", "caption"}, "why"}`.
- **Clip mode** gets a `<request>` (`match_id`, `tags`, `aspect`, `seconds`, `caption`). It reuses a clip it already
  made or cuts a new one into the profile's `clip_dir`, and answers with `{"clip": "<path>", "reused", "notes"}`.

[Stillbreaker](https://stillbreaker.com) is the first real profile. Its skill cuts clips from the game's own recorded
footage with ffmpeg, and keeps an index of clips it can reuse.

## Safety

Thread text is untrusted input from the internet, so earshot keeps it away from anything that can act:

- The **draft** run gets only the `Read`, `Glob` and `Grep` tools (`--tools`), no MCP servers (`--strict-mcp-config`),
  and no saved session. Its output is checked against a JSON schema.
- The **clip** run can run commands, so it never sees the thread. It gets only tags from the profile's fixed list, an
  aspect ratio from a fixed set, a length between 5 and 30 seconds, and a caption stripped of everything but plain text.
- The dashboard serves clips only from inside the profile's `clip_dir`. It binds to localhost by default and has no
  login of its own, so keep it on localhost or a private network.

## Learning from you

Mark each match **Posted** or **Skip**. The last 20 decisions go into Haiku's scoring prompt as examples of what you do
and don't answer. Posted replies, including your edits, go into the draft prompt as voice examples.

## Development

```sh
.venv/bin/pytest
```

The source connectors are adapted from [Harken](https://github.com/VladUZH/harken) (MIT). See [NOTICE](NOTICE).

MIT licensed.
