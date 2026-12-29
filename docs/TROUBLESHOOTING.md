# Troubleshooting

## Setup and install

### The skill doesn't trigger
Mention Search Console and the issue in your request ("fix my GSC 404s and redirect issues, exports in
~/Downloads/gsc"). Check it's installed: `ls ~/.claude/skills/gsc-indexing-fixer/SKILL.md`, or `/plugin` for the
plugin. Restart Claude Code after installing.

### `python3: command not found` or a syntax error
You need Python 3.9+. On Windows use `py -3` in place of `python3`, or install Python from python.org and tick
"Add to PATH".

### `error: No state at gsc-fix/state.json`
The workspace hasn't been created in this folder. Run `state.py init`, or point `--workspace` at the existing one.

### `already exists. Resume with it, or pass --force`
A previous run's workspace is there. Say "continue the GSC fixes" to resume. Use `--force` only if you
really want to start over (it replaces the state).

## Ingesting exports

### `unknown_reason` for a file
The reason couldn't be read from Metadata.csv or the file name. Re-run with `--reason <slug>`
([slugs](COMMANDS.md#ingestpy-load-exports)), or rename the file, e.g. `crawled-not-indexed.csv`.

### Fewer URLs than Search Console shows
GSC exports at most 1,000 example URLs per reason. Fix the patterns those show, deploy, then export again.
URLs on other hosts are skipped on purpose (`skipped_other_host` in the output).

## Live check

### Lots of `403` or `503`, or everything is `fetch_error`
Your CDN or WAF (Cloudflare, Akamai, Sucuri...) may be challenging automated requests. Options:
- Lower the rate: `--rps 1 --workers 1`.
- Allowlist the tool's User-Agent (`gsc-indexing-fixer/...`) or your IP in the WAF for the audit.
- Compare `--ua googlebot` with the default. If only one is blocked, the problem is UA-specific. Then confirm
  what real Googlebot gets with GSC's **Test live URL**. Some WAFs block fake Googlebot strings, which is correct.

### It's slow
The default is 3 requests per second (about 6 minutes per 1,000 URLs) to be polite to your server. On your own
staging server you can raise `--rps` and `--workers`. Runs checkpoint every 100 URLs, so you can stop and
continue with `--only-unchecked`.

### A URL shows `canonical_other` on my dev server
With `--base`, canonicals that point to the production host but have the same path count as self. If the path
differs too, the canonical really does point elsewhere.

### Sitemap error: `refused or invalid XML`
The sitemap has a DTD/entity declaration (refused for safety; sitemaps never need one) or is malformed. Google
may also fail to read it. Fix the generator so it outputs plain sitemap XML.

### `over 50 MB uncompressed`
Google ignores sitemap files over 50 MB or 50,000 URLs. Split it with a sitemap index.

## Grouping and verification

### Too many tiny groups, or one huge mixed group
Use `group.py --regroup --max-groups 10` for finer groups, or `--max-groups 3` for coarser ones. Then let the
agent `split-group` or `merge-groups` by cause. Signatures can't tell two clean `200` pages apart by content,
so the agent has to look at the pages.

### `verify` says `regressed` but the fix is deployed
- Did you re-check after deploying? `live_check.py --group-status fixed` (or `--group <id>`).
- Caches: a CDN may still serve the old redirect or headers. Purge, then re-check.
- Is the `--expect` right? For example, `in_sitemap=false` fails while the old sitemap is still cached.
- `state.py show --group <id>` shows the failing URLs with what they returned.

### GSC still shows the issue after fixing
Expected. GSC lags days to weeks. Judge fixes by the live check, click **Validate fix** once per reason, and
recheck in about 2 weeks. See [`google-limits.md`](../skills/gsc-indexing-fixer/references/google-limits.md).

## URL Inspection (optional)

### `403 PERMISSION_DENIED`
The property string is wrong. A Domain property is `sc-domain:example.com`; a URL-prefix property is the exact
`https://www.example.com/` with the trailing slash. The account must have access to that property.

### Quota exceeded
2,000 inspections per day per property. The skill only inspects 2–3 samples per group, so this usually means
something else is using the same property's quota.

## Getting help

Open an issue with the bug template: the command, its JSON output (remove anything private) and the live
behaviour of one affected URL. For security problems, see [SECURITY.md](../SECURITY.md).
