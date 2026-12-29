"""Shared helpers for the gsc-indexing-fixer scripts. Python 3.9+, stdlib only."""

import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit

VERSION = "0.1.3"
STATE_VERSION = 1
DEFAULT_WORKSPACE = "gsc-fix"

# GSC "Why pages aren't indexed" reasons. Order matters for matching: more specific
# patterns come before the generic ones they contain (soft 404 before 404, etc.).
REASONS = [
    ("soft-404", "Soft 404", [r"soft[\s_-]*404"]),
    ("redirect-error", "Redirect error", [r"redirect[\s_-]*error"]),
    ("page-with-redirect", "Page with redirect", [r"page[\s_-]*with[\s_-]*redirect", r"\bredirect"]),
    ("google-chose-different-canonical", "Duplicate, Google chose different canonical than user",
     [r"google[\s_-]*chose", r"different[\s_-]*canonical"]),
    ("duplicate-no-canonical", "Duplicate without user-selected canonical",
     [r"without[\s_-]*user", r"duplicate[\s_-]*without", r"no[\s_-]*canonical"]),
    ("alternate-canonical", "Alternate page with proper canonical tag",
     [r"alternate", r"proper[\s_-]*canonical"]),
    ("excluded-noindex", "Excluded by 'noindex' tag", [r"noindex"]),
    ("blocked-robots", "Blocked by robots.txt", [r"robots"]),
    ("crawled-not-indexed", "Crawled - currently not indexed", [r"crawled"]),
    ("discovered-not-indexed", "Discovered - currently not indexed", [r"discovered"]),
    ("server-error-5xx", "Server error (5xx)", [r"5xx", r"server[\s_-]*error"]),
    ("blocked-401", "Blocked due to unauthorized request (401)", [r"401", r"unauthori[sz]ed"]),
    ("blocked-403", "Blocked due to access forbidden (403)", [r"403", r"forbidden"]),
    ("blocked-4xx", "Blocked due to other 4xx issue", [r"4xx"]),
    ("not-found-404", "Not found (404)", [r"404", r"not[\s_-]*found"]),
]
REASON_NAMES = {slug: name for slug, name, _ in REASONS}

GROUP_STATUSES = ("pending", "analysed", "fixed", "verified", "regressed", "skipped")
FIX_TYPES = ("auto_fix", "needs_human", "no_action")
BUCKETS = ("rank", "noindex", "remove")


def match_reason(text):
    """Return the reason slug whose pattern matches `text` (a filename or GSC label), or None."""
    if not text:
        return None
    t = text.lower()
    for slug, name, patterns in REASONS:
        if slug == t or name.lower() == t:
            return slug
    for slug, _name, patterns in REASONS:
        if any(re.search(p, t) for p in patterns):
            return slug
    return None


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def norm_url(url):
    """Normalise for comparison: lowercase scheme/host, drop default port and fragment.
    Path and trailing slash are kept as-is because Google treats them as different URLs."""
    if not url:
        return url
    p = urlsplit(url.strip())
    scheme = p.scheme.lower()
    host = (p.hostname or "").lower()
    port = p.port
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        host = f"{host}:{port}"
    return urlunsplit((scheme, host, p.path or "/", p.query, ""))


def path_of(url):
    p = urlsplit(url)
    return (p.path or "/") + (f"?{p.query}" if p.query else "")


def site_host(site):
    return (urlsplit(site).hostname or "").lower().removeprefix("www.")


def host_allowed(url, site, extra_hosts=()):
    """Only the user's own site (any subdomain of it) and explicitly allowed hosts."""
    host = (urlsplit(url).hostname or "").lower()
    base = site_host(site)
    if host == base or host.endswith("." + base):
        return True
    return host in {h.lower() for h in extra_hosts}


def ws_path(workspace, *parts):
    return os.path.join(workspace, *parts)


def state_file(workspace):
    return ws_path(workspace, "state.json")


def load_state(workspace):
    path = state_file(workspace)
    if not os.path.exists(path):
        die(f"No state at {path}. Run: state.py init --workspace {workspace} --site <url>")
    with open(path, encoding="utf-8") as f:
        state = json.load(f)
    if state.get("version") != STATE_VERSION:
        die(f"Unsupported state version {state.get('version')} in {path}")
    return state


def save_state(workspace, state):
    """Atomic write so an interrupted run never leaves a half-written state.json."""
    state["updated"] = now_iso()
    os.makedirs(workspace, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=workspace, prefix=".state.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, state_file(workspace))


def item_key(reason, url):
    return f"{reason}|{url}"


def die(msg, code=1):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def emit(obj):
    """Print a compact JSON result for Claude to read."""
    print(json.dumps(obj, indent=1, ensure_ascii=False))
