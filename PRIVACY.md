# Privacy

gsc-indexing-fixer runs on your machine. There's no server, account, telemetry or analytics.

## What leaves your machine

| Request | To | When | What's sent |
|---|---|---|---|
| HTTP GET of each queued URL | **your own site only** (and its subdomains) | `live_check.py` | A normal GET with the User-Agent `gsc-indexing-fixer/<version> (site-owner indexing audit; +repo URL)`, or Googlebot's string if you pass `--ua googlebot` |
| GET `/robots.txt` and sitemaps | your own site | `live_check.py` | Same |
| GET to a dev server or staging host | the host you pass with `--base` / `--allow-host` | only when you pass it | Same |
| URL Inspection API (optional) | Google | only if you've installed and authorised the claude-seo plugin and the agent runs it | The sample URLs, through claude-seo's own credentials |

Nothing else is sent. Redirects to other hosts are recorded, not followed. The scripts never send your exports,
results or code anywhere.

Your AI agent (Claude Code or another) reads the files and command output as part of your conversation, under
that agent's own privacy terms. This tool doesn't change that.

## What stays local

Everything goes in the workspace folder you choose (default `gsc-fix/`):

- `exports/`: copies of the GSC exports you gave it
- `state.json`: URLs, live-check results, groups, decisions, a log of runs
- `ANALYSIS.md`, `analysis/*.csv`, `FIXES.md`, `GSC-CHECKLIST.md`

These contain your site's URLs and page titles, which may be non-public. Add `gsc-fix/` to your site
repo's `.gitignore` (the skill suggests this) and delete the folder when you're done.

## Credentials

The tool reads and stores **no credentials**. It doesn't use Google OAuth or API keys itself. Optional URL
Inspection uses the claude-seo plugin's own configuration, which this tool never reads.
