#!/usr/bin/env python3
"""Check what every queued URL returns right now. Free and unlimited, unlike URL Inspection.

Per URL: status, redirect chain (followed hop by hop, loops detected), final URL, canonical
(<link> and HTTP Link header), meta robots / googlebot and X-Robots-Tag, robots.txt verdict
for Googlebot, sitemap membership, title, H1 count, visible word count, HTML bytes, and
flags that point at the likely cause. Results go into state.json under "live".

  live_check.py [--workspace gsc-fix] [--reason SLUG] [--group ID] [--group-status fixed]
                [--only-unchecked] [--base http://localhost:3000] [--sitemap URL ...]
                [--rps 3] [--workers 4] [--ua default|googlebot] [--limit N]

--base rewrites each URL's scheme and host, so fixes can be checked on a local dev server
before deploying. Only the site's own host (and its subdomains) is ever requested.
"""

import argparse
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pyexpat import ExpatError, ParserCreate
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (DEFAULT_WORKSPACE, VERSION, die, emit, host_allowed, load_state,  # noqa: E402
                     norm_url, now_iso, path_of, save_state)

UA = {
    "default": f"gsc-indexing-fixer/{VERSION} (site-owner indexing audit; +https://github.com/OjhaGopal/gsc-indexing-fixer)",
    # What Google's smartphone crawler sends. Some CDNs/WAFs block unverified Googlebot UAs;
    # use it only to compare against the default and spot UA-dependent rendering.
    "googlebot": ("Mozilla/5.0 (Linux; Android 6.0.1; Nexus 5X Build/MMB29P) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36 "
                  "(compatible; Googlebot/2.1; +http://www.google.com/bot.html)"),
}
MAX_HOPS = 10
MAX_BYTES = 3 * 1024 * 1024
GOOGLEBOT_LIMIT = 2 * 1024 * 1024
SITEMAP_MAX_BYTES = 50 * 1024 * 1024  # Google's per-file sitemap limit
ROBOTS_MAX_BYTES = 500 * 1024  # Google ignores robots.txt content past 500 KiB
MAX_RULE_LEN = 2048
ASSET_RX = re.compile(r"\.(js|mjs|css|map|json|xml|txt|woff2?|ttf|otf|eot|png|jpe?g|gif|webp|avif|svg|ico|mp4|webm|m3u8|ts|mp3|pdf|zip)$", re.I)
SOFT404_RX = re.compile(r"\b(404|not found|page (?:does not|doesn't) exist|no longer available|nothing (?:was )?found|page not found)\b", re.I)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


class Throttle:
    def __init__(self, rps):
        self.interval = 1.0 / rps if rps > 0 else 0
        self.lock = threading.Lock()
        self.next_at = 0.0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            delay = self.next_at - now
            self.next_at = max(now, self.next_at) + self.interval
        if delay > 0:
            time.sleep(delay)


class PageParser(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.canonicals, self.robots, self.title, self.h1 = [], [], "", 0
        self.scripts = 0
        self._skip = 0
        self._in_title = False
        self._text = []

    def handle_starttag(self, tag, attrs):
        d = {k.lower(): (v or "") for k, v in attrs}
        if tag == "link" and "canonical" in d.get("rel", "").lower().split():
            self.canonicals.append(d.get("href", "").strip())
        elif tag == "meta" and d.get("name", "").lower() in ("robots", "googlebot"):
            self.robots.append(d.get("content", "").lower())
        elif tag == "title":
            self._in_title = True
        elif tag == "h1":
            self.h1 += 1
        if tag == "script":
            self.scripts += 1
        if tag in self.SKIP:
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self._text.append(data)

    @property
    def words(self):
        return len(re.findall(r"\w{2,}", " ".join(self._text)))


def safe_url(url):
    """Percent-encode characters a browser would encode (GSC exports contain URLs with spaces)."""
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, quote(p.path, safe="/%:@!$&'()*+,;=-._~"),
                       quote(p.query, safe="/%:@!$&'()*+,;=-._~?"), ""))


def fetch(url, ua, throttle, timeout, max_bytes=MAX_BYTES):
    """One request, no redirect following. Returns (status, headers, body_bytes, error)."""
    throttle.wait()
    try:
        req = urllib.request.Request(safe_url(url), headers={"User-Agent": ua, "Accept": "text/html,*/*;q=0.8",
                                                             "Accept-Encoding": "gzip, deflate"})
    except ValueError as e:
        return None, {}, b"", f"invalid_url: {e}"
    for attempt in (1, 2):
        try:
            with OPENER.open(req, timeout=timeout) as r:
                return r.status, r.headers, read_body(r, max_bytes), None
        except urllib.error.HTTPError as e:
            body = read_body(e, max_bytes) if e.code < 300 or e.code >= 400 else b""
            return e.code, e.headers, body, None
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            if attempt == 2:
                return None, {}, b"", f"{type(e).__name__}: {getattr(e, 'reason', e)}"
            time.sleep(1.0)
        except Exception as e:  # malformed URL/headers from the wild: record it, keep going
            return None, {}, b"", f"{type(e).__name__}: {e}"


def inflate(raw, limit):
    """Decompress gzip / zlib / raw deflate without ever producing more than `limit` bytes
    (a few KB of gzip can expand to gigabytes). Returns (data, exceeded_limit)."""
    for wbits in (47, -15):  # 47 = auto-detect gzip or zlib header; -15 = raw deflate
        try:
            out = zlib.decompressobj(wbits).decompress(raw, limit + 1)
        except zlib.error:
            continue
        return out[:limit], len(out) > limit
    raise ValueError("not gzip/deflate data")


def read_body(resp, max_bytes=MAX_BYTES):
    try:
        raw = resp.read(max_bytes + 1)
    except Exception:
        return b""
    if (resp.headers.get("Content-Encoding") or "").lower() in ("gzip", "deflate"):
        try:
            return inflate(raw, max_bytes)[0]
        except ValueError:
            return raw
    return raw


def link_header_canonical(headers):
    values = headers.get_all("Link") if hasattr(headers, "get_all") else None
    for value in values or []:
        for part in value.split(","):
            if re.search(r'rel\s*=\s*"?canonical"?', part, re.I):
                m = re.search(r"<([^>]+)>", part)
                if m:
                    return m.group(1).strip()
    return None


def rewrite(url, base):
    if not base:
        return url
    b, u = urlsplit(base), urlsplit(url)
    return urlunsplit((b.scheme, b.netloc, u.path, u.query, ""))


def check_url(url, ctx):
    target = rewrite(url, ctx["base"])
    chain, seen, current = [], set(), target
    status = headers = body = error = None
    for _ in range(MAX_HOPS + 1):
        if norm_url(current) in seen:
            chain.append({"url": current, "status": "loop"})
            error = "redirect_loop"
            break
        seen.add(norm_url(current))
        if not ctx["host_ok"](current):
            chain.append({"url": current, "status": "offsite"})
            break
        status, headers, body, error = fetch(current, ctx["ua"], ctx["throttle"], ctx["timeout"])
        loc = headers.get("Location") if headers and status and 300 <= status < 400 else None
        chain.append({"url": current, "status": status, **({"location": loc} if loc else {})})
        if error or not loc:
            break
        current = urljoin(current, loc)
    else:
        error = "too_many_redirects"

    first, last = chain[0], chain[-1]
    res = {
        "checked_at": now_iso(),
        "requested": target,
        "base_rewritten": bool(ctx["base"]),
        "status": first["status"],
        "final_status": last["status"],
        "final_url": last["url"],
        "hops": len(chain) - 1,
        "chain": [f"{c['status']}" for c in chain],
        "error": error,
        "flags": [],
    }
    if len(chain) > 1:
        res["redirect_target"] = chain[1]["url"]
    flags = res["flags"]
    if error == "redirect_loop":
        flags.append("redirect_loop")
    if error == "too_many_redirects":
        flags.append("redirect_too_long")
    if res["hops"] > 1:
        flags.append("redirect_chain")
    if any(c["status"] in (302, 303, 307) for c in chain[:-1]):
        flags.append("temporary_redirect")
    if last["status"] == "offsite":
        flags.append("redirects_offsite")
    if error and not error.startswith("redirect") and error != "too_many_redirects":
        flags.append("fetch_error")

    fs = res["final_status"]
    if isinstance(fs, int):
        if fs >= 500:
            flags.append("server_error")
        elif fs in (401, 403):
            flags.append("auth_blocked")
        elif fs in (404, 410):
            flags.append("gone" if fs == 410 else "not_found")
        elif 400 <= fs < 500:
            flags.append("client_error")

    if headers:
        xrt = ", ".join(headers.get_all("X-Robots-Tag") or []) if hasattr(headers, "get_all") else ""
        res["x_robots_tag"] = xrt.lower() or None
        res["content_type"] = headers.get("Content-Type")
    ctype = (res.get("content_type") or "").lower()
    path = urlsplit(url).path
    if ASSET_RX.search(path) or "/_next/" in path or (ctype and "html" not in ctype and fs == 200):
        res["is_asset"] = True
        flags.append("not_a_page")

    if fs == 200 and body and "html" in (ctype or "text/html"):
        p = PageParser()
        try:
            p.feed(body.decode("utf-8", "replace"))
        except Exception:
            pass
        res["html_bytes"] = len(body)
        res["title"] = re.sub(r"\s+", " ", p.title).strip()[:200]
        res["h1"] = p.h1
        res["words"] = p.words
        res["scripts"] = p.scripts
        res["meta_robots"] = ", ".join(p.robots) or None
        canons = [urljoin(res["final_url"], c) for c in p.canonicals if c]
        header_canon = link_header_canonical(headers)
        if header_canon:
            canons.append(urljoin(res["final_url"], header_canon))
        uniq = list(dict.fromkeys(norm_url(c) for c in canons))
        res["canonical"] = uniq[0] if uniq else None
        if len(uniq) > 1:
            flags.append("canonical_conflict")
            res["canonicals"] = uniq
        if not uniq:
            flags.append("canonical_missing")
        elif not same_page(uniq[0], res["final_url"], ctx["base"]):
            flags.append("canonical_other")
        if len(body) > GOOGLEBOT_LIMIT:
            flags.append("html_over_2mb")
        if res["words"] < 60 and p.scripts >= 5:
            flags.append("client_rendered_suspect")
        elif res["words"] < 250:
            flags.append("thin")
        if SOFT404_RX.search(res["title"]) or (res["words"] < 120 and SOFT404_RX.search(" ".join(p._text)[:2000])):
            flags.append("soft404_suspect")
    if "noindex" in (res.get("meta_robots") or "") or "noindex" in (res.get("x_robots_tag") or ""):
        res["noindex"] = True
        flags.append("noindex_header" if "noindex" in (res.get("x_robots_tag") or "") else "noindex_meta")

    rp = ctx["robots"].get(host_key(target))
    if rp is not None:
        blocked = not rp.can_fetch("Googlebot", target)
        res["robots_blocked"] = blocked
        if blocked:
            flags.append("robots_blocked")
            if res.get("noindex"):
                flags.append("noindex_hidden_by_robots")
    if ctx["sitemap_urls"] is not None:
        res["in_sitemap"] = norm_url(url) in ctx["sitemap_urls"]
        if res["in_sitemap"] and (res["status"] != 200 or "canonical_other" in flags or res.get("noindex")):
            flags.append("sitemap_lists_non_canonical")
    return url, res


def same_page(a, b, base):
    return norm_url(a) == norm_url(b) or (bool(base) and path_of(a) == path_of(b))


def host_key(url):
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}".lower()


class Robots:
    """robots.txt as Google reads it (RFC 9309): only the most specific matching user-agent
    group applies, the longest matching rule wins, Allow wins a tie, and `*` / `$` are wildcards.
    urllib.robotparser ignores the wildcards, which gets rules like `Disallow: /*/tree/` wrong."""

    def __init__(self, text):
        # agent -> the rule lists of every group naming it. Agents in one group share that group's
        # single list, so memory grows with the file, not with agents x rules.
        self.groups = {}
        agents, rules, in_rules = set(), [], False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            key, sep, val = line.partition(":")
            if not sep:
                continue
            key, val = key.strip().lower(), val.strip()
            if key == "user-agent":
                if in_rules:
                    agents, rules, in_rules = set(), [], False
                agent = val.lower()
                if agent not in agents:
                    agents.add(agent)
                    self.groups.setdefault(agent, []).append(rules)
            elif key in ("allow", "disallow"):
                in_rules = True
                if agents and val and len(val) <= MAX_RULE_LEN:  # empty Disallow = allow everything
                    anchored = val.endswith("$")
                    parts = re.sub(r"\*+", "*", val[:-1] if anchored else val).split("*")
                    rules.append((key == "allow", val, parts, anchored))

    @staticmethod
    def _matches(parts, anchored, path):
        """Wildcard match without backtracking: each `*`-separated part is found left to right
        with str.find (leftmost is always safe for `*`-only globs). A regex translation of
        patterns like `/*a*a*a...*b$` backtracks exponentially and could hang a run."""
        if not path.startswith(parts[0]):
            return False
        pos = len(parts[0])
        if len(parts) == 1:
            return not anchored or pos == len(path)
        for part in parts[1:-1]:
            i = path.find(part, pos)
            if i < 0:
                return False
            pos = i + len(part)
        last = parts[-1]
        if anchored:
            return path.endswith(last) and len(path) - len(last) >= pos
        return path.find(last, pos) >= 0

    def can_fetch(self, ua, url):
        p = urlsplit(url)
        path = (p.path or "/") + (f"?{p.query}" if p.query else "")
        if path == "/robots.txt":
            return True
        token = ua.lower()
        named = [a for a in self.groups if a != "*" and token.startswith(a)]
        rule_lists = self.groups.get(max(named, key=len) if named else "*", [])
        best = None
        for allow, pattern, parts, anchored in (r for lst in rule_lists for r in lst):
            if self._matches(parts, anchored, path) and (best is None or len(pattern) > len(best[1])
                                                          or (len(pattern) == len(best[1]) and allow)):
                best = (allow, pattern)
        return best is None or best[0]


def load_robots(origin, ua, throttle, timeout, site_checks):
    # Google reads only the first 500 KiB of robots.txt; so do we.
    status, _h, body, err = fetch(origin + "/robots.txt", ua, throttle, timeout, ROBOTS_MAX_BYTES)
    body = body[:ROBOTS_MAX_BYTES]
    site_checks.setdefault("robots_txt", {})[origin] = {"status": status, "error": err}
    if status == 200:
        text = body.decode("utf-8", "replace")
        sitemaps = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", text)
        site_checks["robots_txt"][origin]["sitemaps"] = sitemaps
        if re.search(r"(?im)^\s*disallow:\s*/\s*$", text):
            site_checks["robots_txt"][origin]["warning"] = "contains 'Disallow: /' (check which user-agent group)"
        return Robots(text), sitemaps
    if status and 400 <= status < 500:
        return Robots(""), []  # Google treats a 4xx robots.txt as "no restrictions"
    # 5xx or unreachable: Google may stop crawling the site. Flag it as a site-wide blocker.
    site_checks["robots_txt"][origin]["blocker"] = "robots.txt unreachable or 5xx; Google may pause crawling"
    return Robots(""), []


def parse_sitemap(body):
    """Return (root element name, <loc> values). Sitemaps never need a DTD, so the parser
    refuses any DOCTYPE or entity declaration wherever it appears and in any encoding."""
    def refuse(*_args):
        raise ValueError("sitemap declares a DTD or entities")

    parser = ParserCreate(namespace_separator=" ")
    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    parser.ExternalEntityRefHandler = refuse
    root, locs, text, in_loc = [], [], [], [False]

    def start(name, _attrs):
        local = name.rsplit(" ", 1)[-1]
        if not root:
            root.append(local)
        if local == "loc":
            in_loc[0] = True
            text.clear()

    def end(name):
        if name.rsplit(" ", 1)[-1] == "loc":
            in_loc[0] = False
            loc = "".join(text).strip()
            if loc:
                locs.append(loc)

    def data(chunk):
        if in_loc[0]:
            text.append(chunk)

    parser.StartElementHandler, parser.EndElementHandler, parser.CharacterDataHandler = start, end, data
    parser.Parse(body, True)
    return (root[0] if root else None), locs


def load_sitemaps(urls, ctx, site_checks, limit_files=200):
    found, queue, seen, files = set(), list(urls), set(), []
    while queue and len(seen) < limit_files:
        sm = queue.pop(0)
        if sm in seen or not ctx["host_ok"](sm):
            continue
        seen.add(sm)
        status, _h, body, err = fetch(sm, ctx["ua"], ctx["throttle"], ctx["timeout"], SITEMAP_MAX_BYTES)
        entry = {"url": sm, "status": status, "error": err, "urls": 0}
        files.append(entry)
        if status != 200 or not body:
            continue
        over = len(body) > SITEMAP_MAX_BYTES
        if sm.endswith(".gz") or body[:2] == b"\x1f\x8b":
            try:
                body, over = inflate(body, SITEMAP_MAX_BYTES)
            except ValueError:
                pass
        if over:
            entry["warning"] = "over 50 MB uncompressed (Google's per-file limit); only the first 50 MB was read"
        try:
            tag, locs = parse_sitemap(body[:SITEMAP_MAX_BYTES])
        except (ExpatError, ValueError) as e:
            entry["error"] = f"refused or invalid XML: {e}"
            continue
        if tag == "sitemapindex":
            queue.extend(locs)
            entry["children"] = len(locs)
        else:
            entry["urls"] = len(locs)
            found.update(norm_url(u) for u in locs)
            if len(locs) > 50000:
                entry["warning"] = "more than 50,000 URLs in one sitemap file"
    site_checks["sitemaps"] = files
    return found


def select_urls(state, a):
    items = state["items"].values()
    if a.reason:
        items = [it for it in items if it["reason"] == a.reason]
    if a.group:
        g = state["groups"].get(a.group) or die(f"no group {a.group}")
        wanted = set(g["urls"])
        items = [it for it in items if it["url"] in wanted]
    if a.group_status:
        gids = {gid for gid, g in state["groups"].items() if g["status"] == a.group_status}
        items = [it for it in items if it.get("group") in gids]
    urls = list(dict.fromkeys(it["url"] for it in items))
    if a.only_unchecked:
        urls = [u for u in urls if u not in state["live"]]
    return urls[: a.limit] if a.limit else urls


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workspace", default=DEFAULT_WORKSPACE)
    ap.add_argument("--reason")
    ap.add_argument("--group")
    ap.add_argument("--group-status", dest="group_status", help="e.g. fixed, to re-check after deploy")
    ap.add_argument("--only-unchecked", action="store_true")
    ap.add_argument("--base", help="check against this origin instead (local dev server / staging)")
    ap.add_argument("--allow-host", action="append", default=[], help="extra host allowed (e.g. staging)")
    ap.add_argument("--sitemap", action="append", default=[], help="sitemap URL(s); default: from robots.txt, else /sitemap.xml")
    ap.add_argument("--no-sitemap", action="store_true")
    ap.add_argument("--rps", type=float, default=3.0, help="max requests per second (default 3)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--timeout", type=float, default=20.0)
    ap.add_argument("--ua", choices=sorted(UA), default="default")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--save-every", type=int, default=100)
    a = ap.parse_args(argv)

    state = load_state(a.workspace)
    urls = select_urls(state, a)
    if not urls:
        emit({"checked": 0, "note": "nothing selected"})
        return
    extra = list(a.allow_host)
    if a.base:
        extra.append(urlsplit(a.base).hostname or "")
    ctx = {
        "base": a.base, "ua": UA[a.ua], "timeout": a.timeout, "throttle": Throttle(a.rps),
        "host_ok": lambda u: host_allowed(u, state["site"], extra), "robots": {}, "sitemap_urls": None,
    }
    site_checks = state.setdefault("site_checks", {})
    sitemap_seeds = list(a.sitemap)
    for origin in sorted({host_key(rewrite(u, a.base)) for u in urls}):
        rp, sms = load_robots(origin, ctx["ua"], ctx["throttle"], ctx["timeout"], site_checks)
        ctx["robots"][origin] = rp
        if not a.sitemap:
            sitemap_seeds.extend(sms)
    if not a.no_sitemap and not a.base:
        if not sitemap_seeds:
            sitemap_seeds = [state["site"].rstrip("/") + "/sitemap.xml"]
        ctx["sitemap_urls"] = load_sitemaps(list(dict.fromkeys(sitemap_seeds)), ctx, site_checks)
        site_checks["sitemap_url_count"] = len(ctx["sitemap_urls"])
        state["sitemap_urls"] = sorted(ctx["sitemap_urls"])  # group.py uses it to spot duplicate paths

    def safe_check(u):
        try:
            return check_url(u, ctx)
        except Exception as e:  # one odd page must not stop a 1,000-URL run
            return u, {"checked_at": now_iso(), "status": None, "final_status": None, "final_url": u,
                       "hops": 0, "chain": [], "error": f"{type(e).__name__}: {e}", "flags": ["fetch_error"]}

    done = 0
    counts = {}
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        for url, res in pool.map(safe_check, urls):
            state["live"][url] = res
            done += 1
            for f in res["flags"]:
                counts[f] = counts.get(f, 0) + 1
            if done % a.save_every == 0:
                save_state(a.workspace, state)
                print(f"... {done}/{len(urls)}", file=sys.stderr)
    state["log"].append({"at": now_iso(), "event": "live_check", "urls": done, "base": a.base, "ua": a.ua})
    save_state(a.workspace, state)
    emit({"checked": done, "flags": dict(sorted(counts.items(), key=lambda kv: -kv[1])),
          "site_checks": {k: v for k, v in site_checks.items() if k != "sitemaps"},
          "sitemap_files": len(site_checks.get("sitemaps", []))})


if __name__ == "__main__":
    main()
