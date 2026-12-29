#!/usr/bin/env python3
"""Workspace state for gsc-indexing-fixer: create, inspect, and update gsc-fix/state.json.

state.json is the single source of truth. Every other script reads and writes it, so a run
can stop at any point and resume later.

  state.py init    --site https://www.example.com [--property sc-domain:example.com] [--repo PATH] [--stack nextjs]
  state.py show    [--reason SLUG] [--group ID] [--json]
  state.py phase   analyse|review|fix|verify|done
  state.py set-group ID [--label ..] [--bucket rank|noindex|remove] [--fix-type auto_fix|needs_human|no_action]
                        [--root-cause ..] [--proposed-fix ..] [--expect ..] [--status ..] [--priority N]
                        [--notes ..] [--add-fix-ref SHA_OR_FILE]
  state.py merge-groups TARGET ID [ID ...]
  state.py split-group ID --match REGEX [--label ..]
  state.py next          # next auto_fix group to work on, highest priority first
  state.py verify [--group ID]   # check live results against each fixed group's --expect
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (BUCKETS, DEFAULT_WORKSPACE, FIX_TYPES, GROUP_STATUSES, REASON_NAMES,  # noqa: E402
                     STATE_VERSION, VERSION, die, emit, load_state, norm_url, now_iso,
                     path_of, save_state, state_file)

PHASES = ("setup", "analyse", "review", "fix", "verify", "done")
STACK_MARKERS = [
    ("nextjs", ["next.config.js", "next.config.mjs", "next.config.ts"]),
    ("nuxt", ["nuxt.config.ts", "nuxt.config.js"]),
    ("astro", ["astro.config.mjs", "astro.config.ts"]),
    ("sveltekit", ["svelte.config.js"]),
    ("gatsby", ["gatsby-config.js", "gatsby-config.ts"]),
    ("hugo", ["hugo.toml", "hugo.yaml", "config.toml"]),
    ("jekyll", ["_config.yml"]),
    ("wordpress", ["wp-config.php", "wp-content"]),
    ("shopify-theme", ["config/settings_schema.json"]),
    ("laravel", ["artisan"]),
    ("django", ["manage.py"]),
    ("rails", ["config/routes.rb"]),
]


def detect_stack(repo):
    if not repo or not os.path.isdir(repo):
        return None
    for stack, markers in STACK_MARKERS:
        if any(os.path.exists(os.path.join(repo, m)) for m in markers):
            return stack
    return "unknown"


def find_claude_seo():
    """Path to claude-seo's gsc_inspect.py if that plugin is installed (optional add-on)."""
    root = os.path.expanduser("~/.claude/plugins/cache")
    if not os.path.isdir(root):
        return None
    hits = []
    for dirpath, dirnames, filenames in os.walk(root):
        if dirpath.count(os.sep) - root.count(os.sep) > 5:
            dirnames[:] = []
            continue
        if "gsc_inspect.py" in filenames and "claude-seo" in dirpath:
            hits.append(os.path.join(dirpath, "gsc_inspect.py"))
    return sorted(hits)[-1] if hits else None


def cmd_init(a):
    if os.path.exists(state_file(a.workspace)) and not a.force:
        die(f"{state_file(a.workspace)} already exists. Resume with it, or pass --force to start over.")
    repo = os.path.abspath(a.repo) if a.repo else None
    state = {
        "version": STATE_VERSION,
        "tool_version": VERSION,
        "site": a.site.rstrip("/"),
        "property": a.property,
        "repo": repo,
        "stack": a.stack or detect_stack(repo),
        "claude_seo_inspect": find_claude_seo(),
        "phase": "setup",
        "created": now_iso(),
        "site_checks": {},
        "exports": [],
        "items": {},
        "live": {},
        "groups": {},
        "log": [],
    }
    for sub in ("exports", "analysis"):
        os.makedirs(os.path.join(a.workspace, sub), exist_ok=True)
    save_state(a.workspace, state)
    emit({k: state[k] for k in ("site", "property", "repo", "stack", "claude_seo_inspect", "phase")})


def summarise(state):
    by_reason = {}
    for it in state["items"].values():
        by_reason.setdefault(it["reason"], {"urls": 0, "checked": 0})
        by_reason[it["reason"]]["urls"] += 1
        if it["url"] in state["live"]:
            by_reason[it["reason"]]["checked"] += 1
    for g in state["groups"].values():
        r = by_reason.setdefault(g["reason"], {"urls": 0, "checked": 0})
        r["groups"] = r.get("groups", 0) + 1
        key = g.get("fix_type") or "unclassified"
        r[key] = r.get(key, 0) + len(g["urls"])
    return by_reason


def group_view(g, examples=5):
    out = {k: v for k, v in g.items() if k != "urls"}
    out["count"] = len(g["urls"])
    out["examples"] = g["urls"][:examples]
    return out


def cmd_show(a):
    s = load_state(a.workspace)
    if a.group:
        g = s["groups"].get(a.group) or die(f"no group {a.group}")
        view = group_view(g, examples=len(g["urls"]))
        view["live"] = {u: s["live"].get(u) for u in g["urls"][:a.limit]}
        emit(view)
        return
    groups = [group_view(g) for g in s["groups"].values() if not a.reason or g["reason"] == a.reason]
    groups.sort(key=lambda g: (g["reason"], -g["count"]))
    emit({
        "site": s["site"], "phase": s["phase"], "stack": s["stack"],
        "site_checks": s.get("site_checks", {}),
        "by_reason": summarise(s),
        "groups": groups if (a.reason or a.json) else [
            {k: g[k] for k in ("id", "reason", "count", "label", "fix_type", "status")} for g in groups],
    })


def cmd_phase(a):
    s = load_state(a.workspace)
    s["phase"] = a.name
    s["log"].append({"at": now_iso(), "event": f"phase:{a.name}"})
    save_state(a.workspace, s)
    emit({"phase": a.name})


def cmd_set_group(a):
    s = load_state(a.workspace)
    g = s["groups"].get(a.id) or die(f"no group {a.id}")
    for field in ("label", "bucket", "root_cause", "proposed_fix", "expect", "status", "notes", "priority"):
        val = getattr(a, field)
        if val is not None:
            g[field] = val
    if a.fix_type is not None:
        g["fix_type"] = a.fix_type
        if g.get("status") == "pending":
            g["status"] = "analysed"
    if a.add_fix_ref:
        g.setdefault("fix_ref", []).append(a.add_fix_ref)
    if a.expect is not None:
        parse_expect(a.expect)  # fail fast on a typo
    s["log"].append({"at": now_iso(), "event": "set-group", "group": a.id})
    save_state(a.workspace, s)
    emit(group_view(g))


def cmd_merge(a):
    s = load_state(a.workspace)
    target = s["groups"].get(a.target) or die(f"no group {a.target}")
    for gid in a.ids:
        g = s["groups"].pop(gid, None) or die(f"no group {gid}")
        if g["reason"] != target["reason"]:
            die(f"{gid} is {g['reason']}, {a.target} is {target['reason']}; groups never span reasons")
        target["urls"].extend(u for u in g["urls"] if u not in target["urls"])
        for u in g["urls"]:
            s["items"][f"{g['reason']}|{u}"]["group"] = a.target
    save_state(a.workspace, s)
    emit(group_view(target))


def cmd_split(a):
    s = load_state(a.workspace)
    g = s["groups"].get(a.id) or die(f"no group {a.id}")
    rx = re.compile(a.match)
    moved = [u for u in g["urls"] if rx.search(u)]
    if not moved:
        die("pattern matched no URLs in that group")
    if len(moved) == len(g["urls"]):
        die("pattern matched every URL; nothing to split")
    g["urls"] = [u for u in g["urls"] if u not in moved]
    n = 1 + max(int(k.rsplit(":", 1)[1]) for k in s["groups"] if k.startswith(g["reason"] + ":"))
    new_id = f"{g['reason']}:{n:03d}"
    s["groups"][new_id] = new_group(new_id, g["reason"], a.label or f"{g['label']} (split: {a.match})",
                                    g.get("pattern", ""), g.get("signature", ""), moved)
    for u in moved:
        s["items"][f"{g['reason']}|{u}"]["group"] = new_id
    save_state(a.workspace, s)
    emit({"kept": group_view(g), "new": group_view(s["groups"][new_id])})


def new_group(gid, reason, label, pattern, signature, urls):
    return {"id": gid, "reason": reason, "reason_name": REASON_NAMES.get(reason, reason),
            "label": label, "pattern": pattern, "signature": signature, "urls": urls,
            "bucket": None, "fix_type": None, "status": "pending", "priority": 5,
            "root_cause": "", "proposed_fix": "", "expect": "", "fix_ref": [], "notes": ""}


def cmd_next(a):
    s = load_state(a.workspace)
    todo = [g for g in s["groups"].values() if g.get("fix_type") == "auto_fix" and g["status"] in ("analysed", "regressed")]
    todo.sort(key=lambda g: (g.get("priority", 5), -len(g["urls"])))
    unclassified = sum(1 for g in s["groups"].values() if not g.get("fix_type"))
    emit({"next": group_view(todo[0]) if todo else None, "remaining": len(todo),
          "unclassified_groups": unclassified})


# --- expectations ------------------------------------------------------------------------
# A fixed group's `expect` says what the live check must show once the fix is deployed,
# as comma-separated predicates, e.g.  "status=301, final_status=200, hops<=1, canonical=self"

EXPECT_RX = re.compile(r"^\s*(\w+)\s*(<=|>=|=|!=)\s*(.+?)\s*$")
EXPECT_FIELDS = {"status", "final_status", "hops", "canonical", "noindex", "in_sitemap", "robots", "final_url", "words"}


def parse_expect(text):
    preds = []
    for part in [p for p in (text or "").split(",") if p.strip()]:
        m = EXPECT_RX.match(part)
        if not m or m.group(1) not in EXPECT_FIELDS:
            die(f"bad expectation '{part.strip()}'. Fields: {', '.join(sorted(EXPECT_FIELDS))}")
        preds.append(m.groups())
    return preds


def actual(field, live, url):
    if field == "status":
        return live.get("status")
    if field == "final_status":
        return live.get("final_status")
    if field == "hops":
        return live.get("hops")
    if field == "final_url":
        return live.get("final_url")
    if field == "words":
        return live.get("words")
    if field == "noindex":
        return bool(live.get("noindex"))
    if field == "in_sitemap":
        return live.get("in_sitemap")
    if field == "robots":
        return "blocked" if live.get("robots_blocked") else "allowed"
    if field == "canonical":
        canon = live.get("canonical")
        if not canon:
            return "missing"
        final = live.get("final_url") or url
        same = norm_url(canon) == norm_url(final) or (live.get("base_rewritten") and path_of(canon) == path_of(final))
        return "self" if same else canon
    return None


def check_pred(pred, live, url):
    field, op, want = pred
    got = actual(field, live, url)
    options = [w.strip() for w in want.split("|")]
    if op in ("<=", ">="):
        try:
            ok = (got is not None) and (got <= int(want) if op == "<=" else got >= int(want))
        except (TypeError, ValueError):
            ok = False
    else:
        def eq(w):
            if isinstance(got, bool):
                return str(got).lower() == w.lower()
            if isinstance(got, int):
                return w.isdigit() and got == int(w)
            if field in ("final_url",) or (field == "canonical" and w not in ("self", "missing")):
                return norm_url(str(got)) == norm_url(w)
            return str(got) == w
        hit = any(eq(w) for w in options)
        ok = hit if op == "=" else not hit
    return ok, got


def cmd_verify(a):
    s = load_state(a.workspace)
    groups = [s["groups"][a.group]] if a.group else [g for g in s["groups"].values() if g["status"] in ("fixed", "regressed", "verified")]
    results = []
    for g in groups:
        preds = parse_expect(g.get("expect"))
        if not preds:
            results.append({"group": g["id"], "error": "no --expect set; cannot verify"})
            continue
        fails = []
        unchecked = 0
        for u in g["urls"]:
            live = s["live"].get(u)
            if not live:
                unchecked += 1
                continue
            for p in preds:
                ok, got = check_pred(p, live, u)
                if not ok:
                    fails.append({"url": u, "expect": "".join(p), "got": got})
                    break
        if unchecked == len(g["urls"]):
            results.append({"group": g["id"], "error": "no live results; run live_check.py first"})
            continue
        g["status"] = "regressed" if fails else "verified"
        g["verified_at"] = now_iso()
        results.append({"group": g["id"], "status": g["status"], "urls": len(g["urls"]),
                        "unchecked": unchecked, "failures": fails[:20], "failure_count": len(fails)})
    s["log"].append({"at": now_iso(), "event": "verify", "groups": [r["group"] for r in results]})
    save_state(a.workspace, s)
    emit(results)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workspace", default=DEFAULT_WORKSPACE)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init")
    p.add_argument("--site", required=True, help="e.g. https://www.example.com")
    p.add_argument("--property", help="GSC property: sc-domain:example.com or https://www.example.com/")
    p.add_argument("--repo", help="site source repo (needed for the fix phase)")
    p.add_argument("--stack", help="override stack detection")
    p.add_argument("--force", action="store_true")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("show")
    p.add_argument("--reason")
    p.add_argument("--group")
    p.add_argument("--limit", type=int, default=50, help="live results shown with --group")
    p.add_argument("--json", action="store_true", help="full group details")
    p.set_defaults(fn=cmd_show)

    p = sub.add_parser("phase")
    p.add_argument("name", choices=PHASES)
    p.set_defaults(fn=cmd_phase)

    p = sub.add_parser("set-group")
    p.add_argument("id")
    p.add_argument("--label")
    p.add_argument("--bucket", choices=BUCKETS)
    p.add_argument("--fix-type", dest="fix_type", choices=FIX_TYPES)
    p.add_argument("--root-cause", dest="root_cause")
    p.add_argument("--proposed-fix", dest="proposed_fix")
    p.add_argument("--expect")
    p.add_argument("--status", choices=GROUP_STATUSES)
    p.add_argument("--priority", type=int, help="0 = site-wide blocker, 5 = default")
    p.add_argument("--notes")
    p.add_argument("--add-fix-ref", dest="add_fix_ref")
    p.set_defaults(fn=cmd_set_group)

    p = sub.add_parser("merge-groups")
    p.add_argument("target")
    p.add_argument("ids", nargs="+")
    p.set_defaults(fn=cmd_merge)

    p = sub.add_parser("split-group")
    p.add_argument("id")
    p.add_argument("--match", required=True)
    p.add_argument("--label")
    p.set_defaults(fn=cmd_split)

    sub.add_parser("next").set_defaults(fn=cmd_next)

    p = sub.add_parser("verify")
    p.add_argument("--group")
    p.set_defaults(fn=cmd_verify)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
