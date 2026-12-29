# gsc-indexing-fixer

[![tests](https://github.com/OjhaGopal/gsc-indexing-fixer/actions/workflows/tests.yml/badge.svg)](https://github.com/OjhaGopal/gsc-indexing-fixer/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> **Status: v0.1.0.** The analysis phase has been tested on a real site with about 1,500 GSC URLs.
> The fix and verify phases work but are new. Review every commit on the branch before you merge it.

A Claude Code skill that turns Google Search Console **"Why pages aren't indexed"** exports into fixes.

You give it the exports (404, Page with redirect, Crawled - currently not indexed, duplicates,
canonicals...). It:

1. **Analyses.** It checks every URL live (status, redirect chain, canonical, noindex, robots.txt,
   sitemap, content), groups URLs that share one cause, and writes `ANALYSIS.md` showing what to
   fix in code, what needs a person, and what's already fine and only waiting for Google to recrawl.
   Then it **stops for your OK**.
2. **Fixes.** On a new git branch it makes one change per group (a redirect rule, a layout canonical,
   the sitemap generator) instead of editing hundreds of pages. It checks each fix against your dev
   server and commits each group on its own. It asks before pushing.
3. **Verifies.** After you deploy, it re-checks production, marks each group verified or regressed,
   and writes `GSC-CHECKLIST.md` with the steps Google has no API for (Validate fix, Test live URL,
   Request indexing, resubmit the sitemap).

It works for any site. It has fix maps for Next.js, WordPress, static generators (Hugo, Astro,
Jekyll, Eleventy), and Nginx/Apache/Cloudflare. The scripts use only the Python 3.9+ standard
library, so there's nothing to install.

## Install

As a plugin:
```
/plugin marketplace add OjhaGopal/gsc-indexing-fixer
/plugin install gsc-indexing-fixer@gsc-indexing-fixer
```

Or copy the skill folder:
```bash
git clone https://github.com/OjhaGopal/gsc-indexing-fixer
cp -r gsc-indexing-fixer/skills/gsc-indexing-fixer ~/.claude/skills/
```

## Use

1. In Search Console go to **Indexing > Pages**, click a reason under "Why pages aren't indexed",
   and use **Export > Download CSV** (a zip). Repeat for each reason. Pasting the table into a `.txt` file also works.
2. Open Claude Code in your site's repo and say something like:
   > Fix my Search Console indexing issues. The exports are in ~/Downloads/gsc/
3. Answer the setup questions (site URL, GSC property, repo), read `gsc-fix/ANALYSIS.md`, and approve the fixes.

Everything is saved in `gsc-fix/state.json`, so you can stop at any point and say "continue the GSC fixes" later.

## What it won't do

- Click **Validate fix** or **Request indexing** for you. Google has no API for either, so you get a checklist.
- Use the Indexing API for ordinary pages. Google limits it to job postings and livestreams.
- Force "Crawled / Discovered - currently not indexed" pages into the index. When those pages are
  technically fine, the problem is content and internal links, so they're handed to you instead of
  being padded with generated text.
- Push, open a PR, or deploy without asking.

## Optional: URL Inspection

If the [claude-seo](https://github.com/AgriciDaniel/claude-seo) plugin is installed and connected to
Google, the skill can inspect 2–3 sample URLs per group to see Google's chosen canonical and last
crawl. It works without it.

## Scripts

| Script | Does |
|---|---|
| `state.py` | init / show / set-group / merge / split / next / verify, with `state.json` as the single source of truth |
| `ingest.py` | Reads GSC zip, CSV or pasted text; gets the reason from Metadata.csv or the file name |
| `live_check.py` | Rate-limited live check of each URL (`--base` points it at a dev server, `--ua googlebot` compares bot rendering) |
| `group.py` | Groups URLs by reason, live signature and shared path prefix |
| `report.py` | Writes `ANALYSIS.md`, `analysis/<reason>.csv`, `FIXES.md`, `GSC-CHECKLIST.md` |

Tests: `python3 -m unittest discover -s tests -v` (they start a local fixture site with one of each fault).

## License

MIT
