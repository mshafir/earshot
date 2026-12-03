# Security

earshot hands text from the internet to Claude, and it runs Claude Code in your repository. If you find a way for a
thread's content to make earshot do something it shouldn't, please report it privately through
[GitHub's security advisories](https://github.com/mshafir/earshot/security/advisories/new) rather than in a public
issue. Examples: reach a tool other than Read, Glob or Grep in a draft run; get thread text into a clip run; read files
outside `clip_dir` through the dashboard.

The dashboard has no authentication. Run it on localhost or a private network only.
