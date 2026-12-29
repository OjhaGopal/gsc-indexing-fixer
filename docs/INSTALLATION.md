# Installation

## Prerequisites

- **Python 3.9 or newer** as `python3`. Check with `python3 --version`. No packages needed.
- **git**, for the fix phase (analysis works without it).
- **Claude Code** for the plugin install, or any coding agent that can run shell commands (see [AGENTS.md](../AGENTS.md)).
- Optional: the [claude-seo](https://github.com/AgriciDaniel/claude-seo) plugin with Google access, for URL Inspection samples.

## Plugin install (recommended)

In Claude Code:
```
/plugin marketplace add OjhaGopal/gsc-indexing-fixer
/plugin install gsc-indexing-fixer@gsc-indexing-fixer
```

Restart Claude Code if the skill doesn't show up straight away.

## Manual install

Personal (all projects):
```bash
git clone https://github.com/OjhaGopal/gsc-indexing-fixer ~/src/gsc-indexing-fixer
cp -r ~/src/gsc-indexing-fixer/skills/gsc-indexing-fixer ~/.claude/skills/
```

Or symlink it so `git pull` updates it:
```bash
ln -s ~/src/gsc-indexing-fixer/skills/gsc-indexing-fixer ~/.claude/skills/gsc-indexing-fixer
```

One project only: copy or symlink into `<project>/.claude/skills/gsc-indexing-fixer`.

## Verify

1. Ask Claude Code: *"What skills do you have for Search Console indexing?"* It should name `gsc-indexing-fixer`.
2. Optionally run the test suite from a clone: `python3 -m unittest discover -s tests -v`. 15+ tests should pass in a few seconds.

## Update

- Plugin: `/plugin marketplace update gsc-indexing-fixer`, then reinstall if prompted.
- Symlinked clone: `git -C ~/src/gsc-indexing-fixer pull`.
- Copied folder: copy it again.

Workspaces (`gsc-fix/state.json`) record the version that created them. If a newer version can't read one,
it says so instead of guessing.

## Uninstall

- Plugin: `/plugin uninstall gsc-indexing-fixer@gsc-indexing-fixer`.
- Manual: `rm -r ~/.claude/skills/gsc-indexing-fixer` (removes only the skill, not your workspaces).
- Workspaces are ordinary folders (`gsc-fix/`). Delete them when you're done.

Problems: [TROUBLESHOOTING.md](TROUBLESHOOTING.md).
