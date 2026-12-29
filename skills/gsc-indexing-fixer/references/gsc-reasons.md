# GSC "Why pages aren't indexed": reason playbook

For each reason: what Google is telling you, how to read the live signature from
`group.py`, the usual causes, the fix, the decision (`auto_fix` / `needs_human` /
`no_action`), and the `--expect` line that proves the fix once deployed.

**First rule for every reason:** GSC data is a snapshot from the last crawl, often weeks old.
If the live check already shows the desired state (e.g. a 404 URL now 301s to a good page),
the group is `no_action`: it's "already fixed, waiting for recrawl". Don't change code for it.

Bucket every group before deciding the fix:

| Bucket | Meaning | Typical end state |
|---|---|---|
| `rank` | A real page that should be in Google | 200, self-canonical, indexable, in sitemap, linked internally |
| `noindex` | Should exist for users but not be in search (filters, sorts, internal search, thin tag pages, query-param variants) | canonical to the main version **or** `noindex`, not in sitemap |
| `remove` | Should not exist (dead, junk, expired, test URLs) | 404/410, or 301 to a genuinely close replacement, not in sitemap |

Signature cheat-sheet (from `group.py`): `301->200` redirect then OK, `chain` more than one
hop, `slash` redirect only adds/removes a trailing slash, `drop-query` redirect only strips
the query, `temp` a 302/307 in the chain, `canon~noquery` canonical is the same path without
the query, `canon~slash` canonical differs only by the slash, `canon->other` canonical points
to a different page, `no-canonical`, `noindex`, `soft404?`, `client-rendered?` (very few
words and many scripts), `asset` (JS/CSS/image/font/media, not a page), `?key` the URL has
query parameters.

---

## Not found (404)
**Meaning:** Google requested the URL and got 404/410.
**Read the live check:**
- Now `301->200` or `308->200`: already redirected; `no_action` (recrawl will clear it).
- `asset` (e.g. `/_next/static/...`, `.woff2`, `.m3u8`): build assets from an old deploy. `no_action`. Never redirect assets.
- `404`: decide per group:
  - Old URL with a clear live successor (renamed slug, moved section, old CMS path, legacy `.php`) → `auto_fix`: add a **single-hop** 301 to the successor. Find successors by slug similarity against the sitemap, or by the site's old→new URL map.
  - URLs under a prefix the router doesn't serve but should (e.g. a whole section 404s because a middleware/route rule misses it) → `auto_fix` in routing/middleware. One fix covers the group.
  - Typos, malformed links, junk (`/|2026-...`, `/undefined`, `/null`, `%20` tails) → usually `no_action`. If they come from your own pages, fix the **links that create them** (find the source with a site crawl or grep); that's `auto_fix`.
  - Truly gone content with no successor → `no_action` (404 is correct) or 410 if you want it dropped faster.
- Also check `in_sitemap`: a 404 listed in the sitemap → remove it from the sitemap generator.
**Don't:** redirect every 404 to the home page (Google treats that as a soft 404).
**Expect:** `status=301|308, final_status=200, hops<=1` (redirected) · `status=404|410, in_sitemap=false` (gone)

## Soft 404
**Meaning:** The page returns 200 but looks like an error/empty page to Google.
**Read:** `soft404?`, `thin`, `client-rendered?`, very low `words`.
**Causes:** "not found" templates served with 200; empty search/category/listing pages;
client-rendered pages whose server HTML is an empty shell; redirects of many URLs to one
generic page.
**Fix:** missing content → return a real 404/410 (`auto_fix`, in the route's not-found
handling). Empty shell that has content in the browser → server-render the content
(`auto_fix` if the stack supports SSR/SSG for that route; see `stack-fixes.md`). Genuinely
thin but wanted → `needs_human` (content).
**Expect:** `status=404|410` · or `final_status=200, words>=300`

## Page with redirect
**Meaning:** The URL redirects; Google indexes the target instead. **This is usually correct.**
**Read:**
- `301->200` / `308->200` single hop, target is canonical and in sitemap → `no_action`. Make sure the sitemap and internal links point to the **target**, not this URL.
- `chain` → `auto_fix`: point the first hop straight at the final URL.
- `temp` (302/307) for a permanent move → `auto_fix`: make it 301/308.
- `slash` with the target's canonical pointing back to the slash-less URL (or vice versa) → a **canonical/redirect loop**. `auto_fix`: pick one form and make the redirect, the canonical, internal links and the sitemap all agree.
- Source URL still in the sitemap (`sitemap_lists_non_canonical`) → `auto_fix` in the sitemap generator.
**Expect:** `status=301|308, final_status=200, hops<=1, in_sitemap=false`

## Redirect error
**Meaning:** Google couldn't follow the redirect: loop, chain too long (Google stops after about 10 hops), redirect to an empty or bad URL, or a redirect URL that's too long.
**Read:** `redirect-loop`, `chain`, a final status that isn't 200.
**Fix:** `auto_fix`. Break the loop and send it to the real target in one hop. Loops often come
from two rules fighting (trailing slash vs. framework `trailingSlash`, `www` vs. apex, `http`
vs. `https`, locale redirects). Find both rules.
**Expect:** `final_status=200, hops<=1`

## Excluded by 'noindex' tag
**Meaning:** Google saw `noindex` (meta robots or `X-Robots-Tag`).
**Read:** `noindex`, and `flags` shows `noindex_meta` or `noindex_header`.
**Decide:** is the noindex intentional? Filters, account and cart pages, thank-you pages,
internal search: intentional, so `no_action`, but remove them from the sitemap. Real
content pages with noindex: an accident (a staging flag left on, a CMS setting, a layout
that sets noindex for a whole section) → `auto_fix` at the source (layout, env flag, header
rule, SEO plugin setting).
**Gotcha:** if the URL is also blocked in robots.txt, Google can't see the noindex.
**Expect:** `final_status=200, noindex=false, canonical=self` · or (intentional) `noindex=true, in_sitemap=false`

## Blocked by robots.txt
**Meaning:** robots.txt disallows the URL for Googlebot. Google may still index the bare URL if it's linked.
**Read:** `robots-blocked`, plus `site_checks.robots_txt` in state.
**Decide:** intentional (admin, cart, API, faceted params) → `no_action`, and don't list them
in the sitemap. Accidental (an over-broad `Disallow`, a leftover `Disallow: /`) → `auto_fix`
in robots.txt. If the goal is "keep it out of the index", **allow** crawling and use
`noindex`. Blocking stops Google from ever seeing the noindex.
**Expect:** `robots=allowed`

## Alternate page with proper canonical tag
**Meaning:** The URL canonicalises to another URL and Google agreed. **Usually correct; nothing to fix.**
**Read:** `canon~noquery` (tracking or UI params), `canon~slash`, `canon->other`.
**Decide:** parameter or variant URLs → `no_action`. If they're being created by your own
internal links (e.g. `?from=nav` on menu links), consider `auto_fix` on the links to save
crawl budget. A real page wrongly canonicalised elsewhere (e.g. every job post → `/careers`)
→ `auto_fix`: give it a self-canonical, **if** it should rank.
**Expect:** usually none · `canonical=self` when you un-canonicalise a real page

## Duplicate without user-selected canonical
**Meaning:** Google thinks the page duplicates another, and the page declares no canonical.
**Read:** `no-canonical`, `client-rendered?`, near-identical `title`/`words` across the group.
**Causes:** pages with no canonical tag; client-rendered pages whose server HTML is identical
(an empty shell) across many URLs; the same content under several paths.
**Fix:** `auto_fix`: add a self-referencing canonical at the template level. Server-render
real content where the shell is empty. If the pages really are duplicates, pick one and
301 or canonicalise the rest.
**Expect:** `final_status=200, canonical=self`

## Duplicate, Google chose different canonical than user
**Meaning:** You declared a canonical; Google picked another URL as canonical.
**Read:** compare `canonical` with the URL Google likely prefers. Typical cases: the
same article under two category paths, `--` vs `-` slug variants, `&` vs `and`, case
variants, sitemap listing a different URL than the canonical.
**Fix:** `auto_fix`: make every signal agree on **one** URL: 301 the duplicates to it, make
the canonical self-referencing on it, internal links and the sitemap list only it. If Google's
choice is actually the better URL, adopt Google's choice.
**Expect:** `status=301|308, final_status=200, hops<=1` (duplicates) · `canonical=self, in_sitemap=true` (the chosen one)

## Crawled - currently not indexed
**Meaning:** Google fetched the page and decided not to index it, for now. **Mostly a
quality, duplication or priority decision, not a bug.**
**Read:** if live shows a technical fault (`noindex`, `canon->other`, `soft404?`,
`client-rendered?`, `404`, redirect), it's really that issue: fix it with that reason's
playbook (`auto_fix`). If the page is clean (200, self-canonical, real content):
- Server HTML is an empty shell or thin but the page has content in the browser → `auto_fix` (server-render).
- Template boilerplate swamps a short unique answer (e.g. 40-word support answers inside a 1,500-word template) → `needs_human` (expand or merge content) **plus** optionally `auto_fix` on the template (move repeated blocks below the main content, add structured headings).
- Real, decent content → `needs_human`: internal links from strong pages, sitemap inclusion, uniqueness. Then wait.
**Don't:** pad pages with generated filler to raise word counts, or spam Request indexing.
**Expect:** for technical fixes, that reason's line. For content groups, none (validate in GSC).

## Discovered - currently not indexed
**Meaning:** Google knows the URL but hasn't crawled it yet. Signals: crawl budget, weak
internal linking, or the server was slow or overloaded.
**Read:** often URLs only found through the sitemap, with no internal links, or URLs that
now redirect/404 (stale sitemap entries).
**Fix:** URLs that redirect or 404 but sit in the sitemap → `auto_fix`: clean the sitemap.
Pages only reachable via JS (no `<a href>`), e.g. blog posts behind "load more" → `auto_fix`:
add crawlable links or pagination. Otherwise `needs_human`: internal linking and prioritisation.
**Expect:** `in_sitemap=false` (for removed URLs) · none for linking work

## Server error (5xx)
**Meaning:** Google got a 5xx. Repeated 5xx slow crawling site-wide.
**Read:** `500`/`502`/`503`/`504`, `server_error`, `fetch-error`.
**Decide:** reproducible on specific routes (a crashing template or API call) → `auto_fix`
in code (priority 0). Intermittent, or only for Googlebot (WAF, rate limit, CDN, host
capacity) → `needs_human` (hosting/CDN). Compare `--ua googlebot` against the default UA to
spot bot blocking.
**Expect:** `final_status=200`

## Blocked due to unauthorized request (401) / access forbidden (403) / other 4xx
**Meaning:** Google got a 401, 403 or other 4xx.
**Decide:** private pages (account, admin, staging) → `no_action`, but remove them from the
sitemap and internal public links. Public pages blocked by a WAF, bot protection, geo-blocking
or a CDN rule → `needs_human` (security config). Run `--ua googlebot` to compare. A route
returning 4xx by mistake (e.g. 400 on a missing param) → `auto_fix`.
**Expect:** `final_status=200` (public pages) · `in_sitemap=false` (private)
