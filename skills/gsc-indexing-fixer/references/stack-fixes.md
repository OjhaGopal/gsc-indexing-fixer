# Where fixes live, by stack

Always find the **one place** that generates a whole group (a route, a layout, a redirect map,
the sitemap generator) before editing. Use `grep -rn` on a distinctive path segment, a canonical
or robots string, or the redirect source to locate it. Verify the mapping with 2 or 3 URLs from
the group before changing anything. If you can't find a single source for a group, split the group.

| Fix type | Next.js (App/Pages Router) | WordPress | Static (Hugo / Astro / Jekyll / Eleventy) | Server / CDN |
|---|---|---|---|---|
| 301 redirect | `redirects()` in `next.config.*` (`permanent: true` = 308), or `middleware.ts` for pattern logic, or a redirects map the config imports | Redirection plugin, or the SEO plugin's redirect manager; `.htaccess` for bulk | `_redirects` (Netlify/Cloudflare Pages), `vercel.json` `redirects`, Hugo `aliases` front matter, Astro `redirects` config | Nginx `return 301`, Apache `Redirect 301`/`RewriteRule`, Cloudflare Bulk Redirects/Rules |
| Real 404/410 | `notFound()` in the page / `generateStaticParams` + `dynamicParams = false`; Pages Router `return { notFound: true }` | Theme `404.php` and make sure missing objects aren't 200 | Don't generate the page; host's 404 page | `return 410;` / `Redirect gone` |
| Canonical | `alternates.canonical` in `metadata` / `generateMetadata`; set `metadataBase`; Pages Router `<link rel="canonical">` in `next/head` | Yoast / Rank Math / SEOPress canonical settings, or `wp_head` filter | Layout/head partial (`<link rel="canonical" href="{{ .Permalink }}">`) | `Link: <...>; rel="canonical"` header (non-HTML files) |
| noindex on/off | `metadata.robots`, or headers in `next.config` / middleware; check env-based "staging" switches | "Discourage search engines" (Settings > Reading), per-post SEO plugin toggle | Front matter flag in the head partial | `X-Robots-Tag` header rule |
| robots.txt | `app/robots.ts` or `public/robots.txt` | SEO plugin's robots editor or a physical file | `static/robots.txt` / `public/robots.txt` | Edge rules can override; check the CDN too |
| Sitemap | `app/sitemap.ts` (or `next-sitemap` config); exclude redirected, 404, noindex and non-canonical URLs | SEO plugin sitemap settings (exclude post types/taxonomies) | Generator config (`@astrojs/sitemap` `filter`, Hugo `sitemap` front matter) | n/a |
| Trailing slash | `trailingSlash` in `next.config` (must agree with canonicals, links and sitemap) | Permalink structure | `trailingSlash` (Astro), `uglyURLs` (Hugo) | Rewrite rule; never two rules that disagree |
| Server-rendered content | Move data fetching to a Server Component / `generateStaticParams`; avoid `'use client'` pages that fetch on mount; check `view-source:` has the text | Usually already SSR; check page builders that inject content with JS | Already static; check client-only islands | n/a |
| Internal links | Components that build links (menus, cards, breadcrumbs); remove tracking params from internal hrefs | Menus, widgets, related-post plugins | Partials | n/a |

Stack-specific traps:
- **Next.js:** `redirects()` with `permanent: true` sends 308 (fine for Google). Middleware runs before
  `redirects()` in some setups; two layers can build chains. `metadataBase` missing means relative
  canonicals. Pages that only fetch in `useEffect` serve empty HTML to crawlers.
- **Cloudflare / OpenNext / Vercel:** platform redirect rules (dashboard, `_redirects`, `vercel.json`)
  can stack on top of app redirects. Check both when you find a chain.
- **WordPress:** a plugin and `.htaccess` can both redirect; caching plugins can keep serving stale headers.
- **Any CDN/WAF:** bot protection can return 403/503 only to Googlebot. Compare with `live_check.py --ua googlebot`,
  then confirm with GSC's Test live URL (the only check that's really Googlebot).

After editing: run the project's build or type-check if it's cheap, then run `live_check.py --group <id> --base <local dev URL>`
and `state.py verify --group <id>` before committing.
