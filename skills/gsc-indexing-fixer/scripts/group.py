#!/usr/bin/env python3
"""Cluster each reason's URLs into candidate groups, so fixes happen per template, not per URL.

Two URLs land in the same group when they share a GSC reason, the same live "signature"
(what the live check found: e.g. 301->200, 404, 200 canon~noquery, 200 noindex) and the same
folder, at the deepest folder level that keeps that signature to --max-groups groups.
Groups are a starting point: Claude names them and merges or splits them with state.py.

  group.py [--workspace gsc-fix] [--reason SLUG] [--min-size 3] [--max-groups 6] [--regroup]
"""

import argparse
import os
import sys
from urllib.parse import parse_qsl, urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import DEFAULT_WORKSPACE, emit, load_state, norm_url, now_iso, save_state  # noqa: E402
from state import new_group  # noqa: E402


def canonical_relation(url, live):
    canon, final = live.get("canonical"), live.get("final_url") or url
    if not canon:
        return None
    c, f = urlsplit(canon), urlsplit(final)
    if norm_url(canon) == norm_url(final):
        return "self"
    if c.netloc.lower() != f.netloc.lower() and c.path == f.path:
        return "canon~host"
    if c.path.rstrip("/") == f.path.rstrip("/") and c.query == f.query:
        return "canon~slash"
    if c.path == f.path and not c.query and f.query:
        return "canon~noquery"
    if c.path.lower() == f.path.lower():
        return "canon~case"
    return "canon->other"


def redirect_relation(url, live):
    target = live.get("redirect_target")
    if not target:
        return ""
    u, t = urlsplit(url), urlsplit(target)
    if u.path.rstrip("/") == t.path.rstrip("/") and u.query == t.query:
        return " slash"
    if u.path == t.path and u.query and not t.query:
        return " drop-query"
    if u.netloc.lower() != t.netloc.lower() and u.path == t.path:
        return " host"
    return ""


def slug_index(sitemap_urls):
    idx = {}
    for u in sitemap_urls or []:
        sg = segments(u)
        if sg:
            idx.setdefault(sg[-1].lower(), []).append(u)
    return idx


def other_path_in_sitemap(url, live, idx):
    """The same last slug listed in the sitemap under a different path: a likely duplicate."""
    if not idx or live.get("in_sitemap") is not False or live.get("final_status") != 200:
        return None
    final = live.get("final_url") or url
    sg = segments(final)
    if not sg:
        return None
    others = [u for u in idx.get(sg[-1].lower(), []) if norm_url(u) != norm_url(final)]
    return others[0] if others else None


def signature(url, live, idx=None):
    if not live:
        return "unchecked"
    flags = set(live.get("flags", []))
    if live.get("is_asset"):
        return "asset"
    if "redirect_loop" in flags:
        return "redirect-loop"
    if live.get("error") and "fetch_error" in flags:
        return "fetch-error"
    first, final, hops = live.get("status"), live.get("final_status"), live.get("hops", 0)
    sig = f"{first}" if not hops else f"{first}->{final}"
    if hops:
        sig += redirect_relation(url, live)
    if hops > 1:
        sig += " chain"
    if "temporary_redirect" in flags:
        sig += " temp"
    if final == 200:
        if live.get("noindex"):
            sig += " noindex"
        rel = canonical_relation(live.get("final_url") or url, live)
        if rel is None:
            sig += " no-canonical"
        elif rel != "self":
            sig += f" {rel}"
        for f, tag in (("robots_blocked", "robots-blocked"), ("soft404_suspect", "soft404?"),
                       ("client_rendered_suspect", "client-rendered?")):
            if f in flags:
                sig += f" {tag}"
        other = other_path_in_sitemap(url, live, idx)
        if other:
            live["sitemap_other_path"] = other
            sig += " sitemap-has-other-path"
    elif "robots_blocked" in flags:
        sig += " robots-blocked"
    if urlsplit(url).query:
        keys = sorted({k for k, _ in parse_qsl(urlsplit(url).query, keep_blank_values=True)})
        sig = f"?{'&'.join(keys)} {sig}"
    return sig


def segments(url):
    return [s for s in urlsplit(url).path.split("/") if s]


def prefix(segs, depth):
    return "/" + "/".join(segs[:depth]) + ("/*" if depth else "*")


def split_by_prefix(items, min_size, max_groups):
    """Split one (reason, signature) bucket by folder. Use the deepest folder level that still
    yields at most `max_groups` groups; folders with fewer than `min_size` URLs fall into "/*".
    Same signature usually means same cause, so fewer, larger groups beat many tiny ones."""
    segs = {it["url"]: segments(it["url"]) for it in items}
    deepest = max((len(sg) for sg in segs.values()), default=0)
    for depth in range(max(deepest - 1, 0), -1, -1):
        assigned = {}
        for it in items:
            sg = segs[it["url"]]
            assigned.setdefault(prefix(sg, min(depth, max(len(sg) - 1, 0))), []).append(it)
        small = [p for p, m in assigned.items() if len(m) < min_size and p != "/*"]
        for p in small:
            assigned.setdefault("/*", []).extend(assigned.pop(p))
        if len(assigned) <= max_groups or depth == 0:
            return assigned
    return {"/*": list(items)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workspace", default=DEFAULT_WORKSPACE)
    ap.add_argument("--reason")
    ap.add_argument("--min-size", type=int, default=3, help="smallest folder group (smaller ones fall into '/*')")
    ap.add_argument("--max-groups", type=int, default=6, help="most folder groups per reason+signature")
    ap.add_argument("--regroup", action="store_true",
                    help="drop groups nobody has classified yet and group their URLs again")
    a = ap.parse_args(argv)

    s = load_state(a.workspace)
    if a.regroup:
        for gid in [gid for gid, g in s["groups"].items()
                    if (not a.reason or g["reason"] == a.reason) and not g.get("fix_type") and g["status"] == "pending"]:
            for u in s["groups"].pop(gid)["urls"]:
                s["items"][f"{gid.rsplit(':', 1)[0]}|{u}"]["group"] = None

    todo = [it for it in s["items"].values() if not it.get("group") and (not a.reason or it["reason"] == a.reason)]
    unchecked = sum(1 for it in todo if it["url"] not in s["live"])

    idx = slug_index(s.get("sitemap_urls"))
    buckets = {}
    for it in todo:
        sig = signature(it["url"], s["live"].get(it["url"]), idx)
        buckets.setdefault((it["reason"], sig), []).append(it)

    existing = {(g["reason"], g["pattern"], g["signature"]): gid for gid, g in s["groups"].items()}
    counters = {}
    for gid in s["groups"]:
        r, n = gid.rsplit(":", 1)
        counters[r] = max(counters.get(r, 0), int(n))
    created, extended = [], []

    for (reason, sig), items in sorted(buckets.items()):
        assigned = split_by_prefix(items, a.min_size, a.max_groups)
        for pat, members in sorted(assigned.items(), key=lambda kv: -len(kv[1])):
            key = (reason, pat, sig)
            if key in existing:
                g = s["groups"][existing[key]]
                g["urls"].extend(m["url"] for m in members)
                extended.append(g["id"])
            else:
                counters[reason] = counters.get(reason, 0) + 1
                gid = f"{reason}:{counters[reason]:03d}"
                s["groups"][gid] = new_group(gid, reason, f"{pat} | {sig}", pat, sig, [m["url"] for m in members])
                existing[key] = gid
                created.append(gid)
            for m in members:
                m["group"] = existing[key]

    s["log"].append({"at": now_iso(), "event": "group", "created": len(created), "extended": len(set(extended))})
    save_state(a.workspace, s)
    by_reason = {}
    for gid in created + sorted(set(extended)):
        g = s["groups"][gid]
        by_reason.setdefault(g["reason"], []).append(
            {"id": gid, "count": len(g["urls"]), "pattern": g["pattern"], "signature": g["signature"],
             "examples": g["urls"][:3]})
    for v in by_reason.values():
        v.sort(key=lambda g: -g["count"])
    emit({"grouped_items": len(todo), "unchecked_items": unchecked, "groups_created": len(created),
          "groups_extended": len(set(extended)), "by_reason": by_reason})


if __name__ == "__main__":
    main()
