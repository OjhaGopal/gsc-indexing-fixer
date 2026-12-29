# Google limits and facts this skill relies on

**Last verified: 2026-12-29.** Google changes these. If something here contradicts what you
see in Search Console or Google's docs today, trust Google and update this file.

## Confirmed (Google documentation)

| What | Limit / rule | What it means for this skill |
|---|---|---|
| Page Indexing report | No API. UI export shows up to 1,000 example URLs per reason. | Input has to be the user's exports. A reason with >1,000 URLs is a sample; fix the patterns, then re-export. |
| "Validate fix", "Request indexing", "Test live URL" | UI only, no API. Request indexing has an unpublished daily cap. | The skill writes a checklist; the person clicks. |
| URL Inspection API | 2,000 calls/day and 600/min **per property**. Returns the **indexed** version, not a live test. | Use it on 2–3 samples per group, never on a whole export. It won't show a fix until Google recrawls. |
| Indexing API | 200 publish requests/day by default. Officially only for `JobPosting` and `BroadcastEvent`-in-`VideoObject` pages. | Don't use it for normal pages. |
| Sitemaps | Max 50,000 URLs or 50 MB (uncompressed) per file; use a sitemap index for more. `<lastmod>` must be W3C Datetime; a time needs a timezone (`2026-12-24T07:49:27Z` or `+05:30`). | The sitemap should list only canonical, indexable 200 URLs. |
| robots.txt and noindex | A URL blocked by robots.txt can't show its `noindex` to Google. A 4xx robots.txt is treated as "no restrictions"; a 5xx can pause crawling. | Never "noindex + Disallow" the same URL. |
| Redirects | Google follows up to 10 hops; fewer is better. 301/308 are permanent, 302/307 temporary. | Fix chains to one hop. |
| Property strings | Domain property = `sc-domain:example.com`; URL-prefix = `https://www.example.com/` (exact, with slash). The wrong form returns 403. | Ask for the exact string in Phase 0. |
| Report lag | Page Indexing data typically lags a few days; validation can take about 2 weeks and fails if any sampled URL still has the issue. | A stale report isn't proof a fix failed. Judge fixes by the live check. |

## Believed true, re-check before relying on it

| Claim | Status |
|---|---|
| Googlebot reads only the first 2 MB of an HTML/CSS/JS file for Search (documented early 2026; PDFs 64 MB). | Very likely correct. `live_check.py` flags `html_over_2mb`. |

## Seen in third-party articles, not confirmed

Don't build rules on these. Mention them only as "reported":
- A new rule from 7 Dec 2026 invalidating `<lastmod>` with a time but no timezone. (A timezone was always required by W3C Datetime; this isn't new.)
- Google removing the Indexing API quota-increase form on 16 Oct 2026.
- FAQ rich results retired for all sites on 7 May 2026. (FAQ rich results were already limited to authoritative government/health sites from Aug 2023.)
- A Search Analytics logging error affecting impressions/CTR/position between May 2025 and Apr 2026.

## Optional: URL Inspection through claude-seo

If the claude-seo plugin is installed, `state.py init` records the path of its `gsc_inspect.py`
in `state.json` as `claude_seo_inspect`. It needs claude-seo's Google credentials (OAuth or a
service account with access to the property). Inspect a few samples per group:

```bash
printf '%s\n' URL1 URL2 URL3 > /tmp/samples.txt
python3 "$(dirname "<claude_seo_inspect>")/claude-seo" run gsc_inspect.py --batch /tmp/samples.txt --domain <site host> --json
```

(If that wrapper isn't present in the installed version, run `python3 <claude_seo_inspect> --batch ...` directly.)
Record what matters (Google-selected canonical, last crawl, coverage state) in the group's `--notes`.
Without claude-seo, skip this step. The live check is enough to decide fixes.
