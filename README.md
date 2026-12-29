<!--
  gsc-indexing-fixer: free, open-source Claude Code skill that fixes Google Search Console
  "Why pages aren't indexed" issues (404, redirects, canonicals, noindex, robots.txt, soft 404,
  crawled/discovered not indexed). Analyse, fix on a git branch, verify live. MIT licensed.
-->

<img src="assets/hero.svg" width="1200" height="420" alt="gsc-indexing-fixer: Search Console's 1,486 not-indexed URLs (Not found 404, Page with redirect, Crawled - currently not indexed and more) go through analyse, fix on a branch, and verify live, and come out as 72 groups each fixed at the source, for example 583 that already redirect and need no action, and 39 /api/ 404s fixed by one route rule." />

<h1 align="center">gsc-indexing-fixer</h1>

<p align="center">
  <b>Fix Google Search Console "pages not indexed" issues from inside <a href="https://claude.com/product/claude-code">Claude Code</a>.</b><br />
  Give it your GSC exports. Get a grouped diagnosis, fixes on a git branch, and proof they worked.
</p>

**gsc-indexing-fixer is a free, open-source Claude Code skill that diagnoses and fixes Google Search
Console "Why pages aren't indexed" issues from your GSC exports.** It checks every URL live, groups
URLs that share one cause (a redirect rule, a template's canonical, the sitemap generator), fixes
each cause once on a git branch, and re-checks production to prove the fix worked.

<p align="center">
  <a href="https://github.com/OjhaGopal/gsc-indexing-fixer/actions/workflows/tests.yml"><img src="https://github.com/OjhaGopal/gsc-indexing-fixer/actions/workflows/tests.yml/badge.svg" alt="tests" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" /></a>
  <img src="https://img.shields.io/badge/python-3.9%2B%20stdlib%20only-informational" alt="Python 3.9+, standard library only" />
  <a href="https://github.com/OjhaGopal/gsc-indexing-fixer/releases"><img src="https://img.shields.io/github/v/release/OjhaGopal/gsc-indexing-fixer" alt="release" /></a>
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#how-does-it-work">How it works</a> ·
  <a href="#what-does-each-search-console-reason-mean">Reasons</a> ·
  <a href="#real-results">Results</a> ·
  <a href="#what-you-get">Output</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="docs/COMMANDS.md">Commands</a>
</p>

> **Status: v0.1 · last updated 2026-12-29.** The analysis phase has been tested on a real site with
> about 1,500 GSC URLs. The fix and verify phases work but are new. Review every commit on the branch
> before you merge it.

---

## What problem does it solve?

Search Console tells you *that* 700 pages are "Not found (404)" and 200 are "Crawled - currently
not indexed". It doesn't tell you that 580 of those 404s already redirect, that 40 come from one
missing middleware rule, or that the rest are junk URLs nobody links to. Working that out by hand
takes days, and fixing it page by page is how sites end up with redirect chains and canonical loops.

This skill does the sorting. It checks every URL live, groups URLs that share a cause, and fixes
the one place that causes each group: a redirect rule, a layout's canonical, the sitemap generator.

## How does it work?

```mermaid
flowchart LR
    A[GSC exports<br/>zip / CSV / pasted] --> B[ingest]
    B --> C[live check<br/>every URL]
    C --> D[group by cause]
    D --> E{You approve<br/>ANALYSIS.md}
    E -->|yes| F[fix one group<br/>per commit, on a branch]
    F --> G[check on dev server]
    G --> F
    F --> H[you deploy]
    H --> I[re-check production<br/>verified / regressed]
    I --> J[GSC-CHECKLIST.md<br/>Validate fix, Test live URL]
```

| Phase | What happens | Touches your code? |
|---|---|---|
| **0. Setup** | Asks for the site, GSC property and repo; detects the stack (Next.js, WordPress, Hugo, Astro...) | No |
| **1. Analyse** | Live-checks each URL (status, redirect chain, canonical, noindex, robots.txt, sitemap, content), groups them, and classifies each group as *fix in code*, *needs a person* or *already fine* | No. Stops for your OK |
| **2. Fix** | On a new branch: one minimal change per group, checked against your dev server, one commit each | Yes, on a branch. Asks before pushing |
| **3. Verify** | After you deploy: re-checks production against each group's expected result, then writes the Search Console checklist | No |

Everything is saved in `gsc-fix/state.json`. Stop at any point and say "continue the GSC fixes" later.

## How is it different from other Search Console tools?

Most indexing tools fall into one of three types. gsc-indexing-fixer is built around a fourth.

| Approach | What it does | The catch |
|---|---|---|
| **Indexing API submitters** | Push URLs to Google's Indexing API | Google allows it only for job postings and livestreams; it doesn't fix why a page isn't indexed |
| **URL Inspection API checkers** | Ask Google about each URL | 2,000 checks per day per site, and they show Google's last crawl, not today's page |
| **Audit-only skills and crawlers** | Report problems and suggest fixes | Someone still has to find which template or rule causes each group, fix it and check the result |
| **gsc-indexing-fixer** | Live-checks every exported URL (free, unlimited), groups them by cause, fixes each cause once in your code on a branch, and verifies each fix against an expected result | Needs your site's repo for the fix phase. Google's "Validate fix" is still a manual click |

## What does each Search Console reason mean?

What Google means by each "Why pages aren't indexed" reason, and what usually fixes it. The full
playbook, with how to tell the cases apart, is in [`references/gsc-reasons.md`](skills/gsc-indexing-fixer/references/gsc-reasons.md).

| GSC reason | What it means | Usual fix |
|---|---|---|
| **Not found (404)** | Google requested the URL and got 404 or 410 | Single-hop 301 to a true successor; leave real dead URLs as 404; remove them from the sitemap. Often already fixed and waiting for recrawl |
| **Soft 404** | The page returns 200 but looks empty or like an error page | Return a real 404/410, or render the missing content on the server |
| **Page with redirect** | The URL redirects, so Google indexes the target. Usually correct | Only fix chains, temporary (302/307) redirects, loops, and redirecting URLs listed in the sitemap |
| **Redirect error** | Google couldn't follow the redirect: a loop, a too-long chain or a bad target | Break the loop; send the URL to its final target in one hop |
| **Excluded by 'noindex' tag** | Google saw `noindex` in a meta tag or the `X-Robots-Tag` header | Remove accidental noindex at its source; keep intentional ones out of the sitemap |
| **Blocked by robots.txt** | robots.txt disallows the URL for Googlebot | Fix over-broad rules. To keep a page out of the index, allow crawling and use noindex |
| **Alternate page with proper canonical tag** | The URL points its canonical at another page and Google agreed. Usually correct | Nothing, unless it's a real page canonicalised by mistake |
| **Duplicate without user-selected canonical** | Google sees duplicates and the page declares no canonical | Add a self-referencing canonical at the template level; server-render empty client-side shells |
| **Duplicate, Google chose different canonical than user** | Google picked a different URL than your canonical | Make redirects, canonicals, internal links and the sitemap all agree on one URL |
| **Crawled - currently not indexed** | Google fetched the page and chose not to index it for now | Fix any technical cause the live check finds; otherwise improve content and internal links. Not a code bug |
| **Discovered - currently not indexed** | Google knows the URL but hasn't crawled it yet | Clean stale sitemap entries; add crawlable internal links; then wait |
| **Server error (5xx)** | Google got a 5xx response | Fix crashing routes in code; check hosting, CDN or WAF for errors that only bots get |
| **Blocked (401 / 403 / other 4xx)** | Google got an auth, forbidden or other client error | Keep private pages out of the sitemap; unblock public pages in WAF or bot-protection rules |

## Real results

The analysis phase was tested against a fintech site's exports (Next.js on Cloudflare, 7 GSC reasons,
1,486 URLs) and compared with a manual analysis of the same exports done earlier that day:

| Finding from the manual analysis | URLs (manual) | URLs (skill) |
|---|---:|---:|
| 404s that already 301 to a live page (nothing to fix, waiting for recrawl) | 598 | 583 |
| Support articles under `/api/` that 404 (one missing route rule) | 37 | 39 |
| Category pages linked with `?from=support` (canonical to the clean URL) | 133 | 132 |
| Job posts canonicalised to `/careers` | 27 | 27 |
| Trailing-slash redirect + canonical pointing back (a loop) | 11 | 11 |
| Temporary 307 redirects that should be permanent | 8 | 8 |
| Same article served under two category paths | ~41 | 41 |

The small differences are URLs whose live behaviour changed between the two runs. It took about
8 minutes at the default 3 requests per second, and produced 72 groups to review instead of 1,486 URLs.

## Install

**As a Claude Code plugin** (recommended):
```
/plugin marketplace add OjhaGopal/gsc-indexing-fixer
/plugin install gsc-indexing-fixer@gsc-indexing-fixer
```

**Or copy the skill:**
```bash
git clone https://github.com/OjhaGopal/gsc-indexing-fixer
cp -r gsc-indexing-fixer/skills/gsc-indexing-fixer ~/.claude/skills/
```

You need Python 3.9 or newer; nothing else gets installed. Other agents (Codex, Cursor, Gemini CLI): see [AGENTS.md](AGENTS.md).
More detail: [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Use

1. In Search Console open **Indexing > Pages**, click a reason under *Why pages aren't indexed*,
   and choose **Export > Download CSV**. Do it for each reason. (Copying the table into a `.txt` works too.)
2. Open Claude Code in your site's repo:
   > Fix my Search Console indexing issues. The exports are in ~/Downloads/gsc/
3. Answer three setup questions, read `gsc-fix/ANALYSIS.md`, and tell it which groups to fix.

## What you get

| File | Contents |
|---|---|
| `gsc-fix/ANALYSIS.md` | Site-wide blockers, a summary per reason, and every group with cause, fix, evidence and example URLs |
| `gsc-fix/analysis/<reason>.csv` | One row per URL: group, live redirect chain, final URL, canonical, noindex, sitemap, flags, action |
| `gsc-fix/FIXES.md` | What was changed for each group (commit SHAs), its verification result, and what was handed to a person |
| `gsc-fix/GSC-CHECKLIST.md` | The clicks Google has no API for: resubmit the sitemap, Test live URL, Validate fix per reason, Request indexing |

## GSC reasons covered

Not found (404) · Soft 404 · Page with redirect · Redirect error · Excluded by 'noindex' tag ·
Blocked by robots.txt · Alternate page with proper canonical tag · Duplicate without user-selected canonical ·
Duplicate, Google chose different canonical than user · Crawled - currently not indexed ·
Discovered - currently not indexed · Server error (5xx) · Blocked (401 / 403 / other 4xx).

Each has a playbook in [`references/gsc-reasons.md`](skills/gsc-indexing-fixer/references/gsc-reasons.md).

## FAQ

**Will it click "Validate fix" or "Request indexing" for me?**
No. Google has no API for either. You get a short checklist to do in the Search Console UI after deploying.

**Does it use the Indexing API to force pages in?**
No. Google allows the Indexing API only for job postings and livestream pages, so the skill doesn't use it for ordinary pages.

**Can it fix "Crawled - currently not indexed"?**
Only when the live check finds a technical cause (noindex, wrong canonical, empty client-rendered HTML,
a soft 404). When the page is technically fine, Google's decision is about content and links, so the
group is handed to you with what it needs. It never pads pages with generated text.

**Does it need Google API credentials?**
No. Optionally, if the [claude-seo](https://github.com/AgriciDaniel/claude-seo) plugin is installed and
connected, it inspects 2–3 sample URLs per group through the URL Inspection API (2,000 calls/day limit).

**What does it send where?**
Only GET requests to your own site, at 3 per second by default. Nothing goes to any other server. See [PRIVACY.md](PRIVACY.md).

**My site blocks bots / is behind Cloudflare.**
See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md). Compare `--ua googlebot` against the default user agent, then use GSC's Test live URL.

**Does it work with WordPress / Hugo / Astro / plain Nginx?**
Yes. Analysis works on any site. For fixes, [`references/stack-fixes.md`](skills/gsc-indexing-fixer/references/stack-fixes.md)
maps each fix type to Next.js, WordPress, static generators and Nginx/Apache/Cloudflare.

## Documentation

| Doc | For |
|---|---|
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Install, update, uninstall, verify |
| [docs/COMMANDS.md](docs/COMMANDS.md) | Every script, flag, live-check flag and `--expect` field |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the pieces fit: phases, state.json, grouping, verification |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common errors and fixes |
| [AGENTS.md](AGENTS.md) | Using it from Codex, Cursor, Gemini CLI or any other agent |
| [PRIVACY.md](PRIVACY.md) · [SECURITY.md](SECURITY.md) | What data goes where; reporting vulnerabilities |

## Contributing

Issues and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first: standard library
only, tests first, and Google facts need a source. Good first contributions: fix maps for more stacks,
and real-world URL cases that group badly.

Run the tests with `python3 -m unittest discover -s tests -v`. They start a local site with one of each fault.

## License and author

Built and maintained by [Gopal Ojha](https://github.com/OjhaGopal), a software engineer who built it
to fix indexing issues on a production fintech site. [MIT](LICENSE) © 2026 Gopal Ojha. If you use it
in research or a write-up, GitHub's **Cite this repository** button uses [CITATION.cff](CITATION.cff).
