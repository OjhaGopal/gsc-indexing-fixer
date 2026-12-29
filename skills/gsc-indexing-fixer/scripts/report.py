#!/usr/bin/env python3
"""Render the workspace reports from state.json. Safe to re-run at any time.

  report.py [--workspace gsc-fix] [--only analysis|fixes|checklist]

Writes:
  ANALYSIS.md            per reason: groups, counts, evidence, proposed fix, auto vs needs-human
  analysis/<reason>.csv  one row per URL (group, live result, flags, action)
  FIXES.md               groups fixed so far, what changed, verification result
  GSC-CHECKLIST.md       the manual Search Console steps (Validate fix, Test live URL, ...)
"""

import argparse
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import DEFAULT_WORKSPACE, REASON_NAMES, REASONS, emit, load_state, now_iso, ws_path  # noqa: E402

ORDER = {slug: i for i, (slug, _n, _p) in enumerate(REASONS)}
# Reasons in the order a person should work through them: blockers first.
WORK_ORDER = ["server-error-5xx", "blocked-robots", "excluded-noindex", "redirect-error", "blocked-401",
              "blocked-403", "blocked-4xx", "not-found-404", "soft-404", "page-with-redirect",
              "google-chose-different-canonical", "duplicate-no-canonical", "alternate-canonical",
              "crawled-not-indexed", "discovered-not-indexed"]
FIX_LABEL = {"auto_fix": "Fix in code", "needs_human": "Needs a person", "no_action": "No action", None: "Not classified yet"}


def md_escape(text):
    return str(text or "").replace("|", "\\|").replace("\n", " ")


def reasons_present(s):
    present = {it["reason"] for it in s["items"].values()}
    return [r for r in WORK_ORDER if r in present] + sorted(present - set(WORK_ORDER))


def groups_for(s, reason):
    gs = [g for g in s["groups"].values() if g["reason"] == reason]
    return sorted(gs, key=lambda g: (g.get("priority", 5), -len(g["urls"])))


def live_cells(live):
    live = live or {}
    chain = "->".join(str(c) for c in live.get("chain", []))
    return [chain, live.get("final_url", ""), live.get("canonical", "") or "",
            "noindex" if live.get("noindex") else "",
            "" if live.get("in_sitemap") is None else str(live.get("in_sitemap")).lower(),
            live.get("words", ""), " ".join(live.get("flags", []))]


def write_csvs(s, ws):
    os.makedirs(ws_path(ws, "analysis"), exist_ok=True)
    written = []
    for reason in reasons_present(s):
        path = ws_path(ws, "analysis", f"{reason}.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["group", "group_label", "url", "gsc_last_crawled", "live_chain", "final_url", "canonical",
                        "noindex", "in_sitemap", "words", "flags", "fix_type", "status", "action"])
            items = sorted((it for it in s["items"].values() if it["reason"] == reason),
                           key=lambda it: (it.get("group") or "~", it["url"]))
            for it in items:
                g = s["groups"].get(it.get("group") or "", {})
                w.writerow([it.get("group") or "", g.get("label", ""), it["url"], it.get("last_crawled") or ""]
                           + live_cells(s["live"].get(it["url"]))
                           + [g.get("fix_type") or "", g.get("status", ""), g.get("proposed_fix", "")])
        written.append(path)
    return written


def site_blockers(s):
    out = []
    sc = s.get("site_checks", {})
    for origin, r in (sc.get("robots_txt") or {}).items():
        if r.get("blocker"):
            out.append(f"`{origin}/robots.txt`: {r['blocker']} (status {r.get('status')}, {r.get('error') or 'no error'})")
        if r.get("warning"):
            out.append(f"`{origin}/robots.txt`: {r['warning']}")
    for sm in sc.get("sitemaps") or []:
        if sm.get("status") != 200 or sm.get("error"):
            out.append(f"Sitemap `{sm['url']}`: status {sm.get('status')} {sm.get('error') or ''}".rstrip())
        if sm.get("warning"):
            out.append(f"Sitemap `{sm['url']}`: {sm['warning']}")
    live = s["live"].values()
    n5 = sum(1 for l in live if "server_error" in l.get("flags", []))
    if n5:
        out.append(f"{n5} queued URLs return 5xx right now.")
    hidden = sum(1 for l in s["live"].values() if "noindex_hidden_by_robots" in l.get("flags", []))
    if hidden:
        out.append(f"{hidden} URLs carry noindex but are blocked by robots.txt, so Google never sees the noindex.")
    big = sum(1 for l in s["live"].values() if "html_over_2mb" in l.get("flags", []))
    if big:
        out.append(f"{big} pages have HTML over 2 MB; Googlebot may not read the end of them.")
    return out


def write_analysis(s, ws):
    lines = [f"# GSC indexing analysis: {s['site']}", "",
             f"Generated {now_iso()} by gsc-indexing-fixer. Phase: **{s['phase']}**."
             f" Property: `{s.get('property') or 'not set'}`. Stack: `{s.get('stack') or 'unknown'}`.", "",
             "Live checks show what each URL returns *today*. GSC's data can be days or weeks old, so a URL "
             "that looks fine now may simply not have been recrawled yet.", ""]
    blockers = site_blockers(s)
    lines += ["## Site-wide blockers", ""]
    lines += [f"- {b}" for b in blockers] if blockers else ["None found."]
    lines += ["", "## Summary", "",
              "| Reason | URLs | Live-checked | Groups | Fix in code | Needs a person | No action | Not classified |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for reason in reasons_present(s):
        items = [it for it in s["items"].values() if it["reason"] == reason]
        gs = groups_for(s, reason)
        by = {k: sum(len(g["urls"]) for g in gs if g.get("fix_type") == k) for k in ("auto_fix", "needs_human", "no_action", None)}
        lines.append(f"| {REASON_NAMES.get(reason, reason)} | {len(items)} | "
                     f"{sum(1 for it in items if it['url'] in s['live'])} | {len(gs)} | {by['auto_fix']} | "
                     f"{by['needs_human']} | {by['no_action']} | {by[None]} |")
    for reason in reasons_present(s):
        gs = groups_for(s, reason)
        total = sum(1 for it in s["items"].values() if it["reason"] == reason)
        lines += ["", f"## {REASON_NAMES.get(reason, reason)}: {total} URLs", ""]
        if not gs:
            lines.append("Not grouped yet. Run `group.py`.")
            continue
        for g in gs:
            lines += [f"### {g['id']}: {md_escape(g['label'])} ({len(g['urls'])} URLs)", "",
                      f"- **Live signature:** `{g['signature']}`, path `{g['pattern']}`",
                      f"- **Decision:** {FIX_LABEL.get(g.get('fix_type'))}"
                      + (f", bucket **{g['bucket']}**" if g.get("bucket") else "") + f", status `{g['status']}`"]
            if g.get("root_cause"):
                lines.append(f"- **Cause:** {g['root_cause']}")
            if g.get("proposed_fix"):
                lines.append(f"- **Fix:** {g['proposed_fix']}")
            if g.get("expect"):
                lines.append(f"- **Done when:** `{g['expect']}`")
            if g.get("notes"):
                lines.append(f"- **Notes:** {g['notes']}")
            lines.append("- **Examples:**")
            for u in g["urls"][:5]:
                live = s["live"].get(u, {})
                chain = "->".join(str(c) for c in live.get("chain", [])) or "unchecked"
                extra = f" -> {live['final_url']}" if live.get("hops") else ""
                lines.append(f"  - `{u}` ({chain}{extra})")
            if len(g["urls"]) > 5:
                lines.append(f"  - ...and {len(g['urls']) - 5} more in `analysis/{reason}.csv`")
            lines.append("")
    path = ws_path(ws, "ANALYSIS.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip() + "\n")
    return path


def write_fixes(s, ws):
    done = [g for g in s["groups"].values() if g["status"] in ("fixed", "verified", "regressed")]
    lines = [f"# Fixes applied: {s['site']}", "", f"Generated {now_iso()}.", ""]
    if not done:
        lines.append("No groups fixed yet.")
    for g in sorted(done, key=lambda g: (ORDER.get(g["reason"], 99), g["id"])):
        lines += [f"## {g['id']}: {md_escape(g['label'])} ({len(g['urls'])} URLs)", "",
                  f"- **Reason:** {g['reason_name']}", f"- **Status:** `{g['status']}`"
                  + (f" (checked {g['verified_at']})" if g.get("verified_at") else ""),
                  f"- **Fix:** {g.get('proposed_fix') or '-'}",
                  f"- **Done when:** `{g.get('expect') or 'not set'}`",
                  f"- **Changes:** {', '.join(f'`{r}`' for r in g.get('fix_ref', [])) or '-'}", ""]
    needs = [g for g in s["groups"].values() if g.get("fix_type") == "needs_human"]
    if needs:
        lines += ["## Handed to a person (not changed in code)", ""]
        for g in sorted(needs, key=lambda g: -len(g["urls"])):
            lines.append(f"- **{g['id']}** {md_escape(g['label'])} ({len(g['urls'])} URLs): {g.get('proposed_fix') or g.get('root_cause') or '-'}")
    path = ws_path(ws, "FIXES.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip() + "\n")
    return path


def write_checklist(s, ws):
    fixed = [g for g in s["groups"].values() if g["status"] in ("fixed", "verified")]
    regressed = [g for g in s["groups"].values() if g["status"] == "regressed"]
    by_reason = {}
    for g in fixed:
        by_reason.setdefault(g["reason"], []).append(g)
    lines = [f"# Search Console checklist: {s['site']}", "",
             "Google has no API for these steps, so do them in the Search Console UI "
             f"(property `{s.get('property') or 'your property'}`) **after the fixes are deployed**.", ""]
    if regressed:
        lines += ["## Stop: these groups failed the live re-check", "",
                  *[f"- {g['id']} {md_escape(g['label'])}. See FIXES.md" for g in regressed],
                  "", "Fix them before validating, or the validation will fail.", ""]
    lines += ["## 1. Sitemaps", "",
              "- [ ] Make sure the sitemap lists only canonical URLs that return 200 (no redirects, 404s or noindex pages).",
              "- [ ] Indexing > Sitemaps: resubmit the sitemap(s).", "",
              "## 2. Spot-check with Test live URL", ""]
    if not by_reason:
        lines.append("- [ ] Nothing fixed yet.")
    for reason in [r for r in WORK_ORDER if r in by_reason] + sorted(set(by_reason) - set(WORK_ORDER)):
        for g in by_reason[reason]:
            for u in g["urls"][:2]:
                lines.append(f"- [ ] `{u}` ({g['id']}). URL Inspection > Test live URL, then check the result matches `{g.get('expect') or 'the fix'}`")
    lines += ["", "## 3. Validate fix (once per reason)", ""]
    for reason in [r for r in WORK_ORDER if r in by_reason] + sorted(set(by_reason) - set(WORK_ORDER)):
        n = sum(len(g["urls"]) for g in by_reason[reason])
        lines.append(f"- [ ] Pages > \"{REASON_NAMES.get(reason, reason)}\" > **Validate fix** ({n} URLs fixed). Click it once; don't click again while it's running.")
    if not by_reason:
        lines.append("- [ ] Nothing to validate yet.")
    lines += ["", "## 4. Request indexing (sparingly)", "",
              "- [ ] Only for a handful of your most important fixed pages. There's an unpublished daily cap, and it doesn't speed up bulk fixes.", "",
              "## 5. Recheck in about 2 weeks", "",
              "- [ ] Export the same reasons again and run `ingest.py` + `live_check.py` on the new export only.",
              "- [ ] Validation can take up to about 2 weeks and fails if Google still sees the issue on a URL.",
              "- [ ] \"Crawled/Discovered - currently not indexed\" can stay put even when the pages are fine. Those are about content quality, internal links and crawl priority, not code."]
    path = ws_path(ws, "GSC-CHECKLIST.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip() + "\n")
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workspace", default=DEFAULT_WORKSPACE)
    ap.add_argument("--only", choices=("analysis", "fixes", "checklist"))
    a = ap.parse_args(argv)
    s = load_state(a.workspace)
    out = []
    if a.only in (None, "analysis"):
        out += write_csvs(s, a.workspace) + [write_analysis(s, a.workspace)]
    if a.only in (None, "fixes"):
        out.append(write_fixes(s, a.workspace))
    if a.only in (None, "checklist"):
        out.append(write_checklist(s, a.workspace))
    emit({"written": out})


if __name__ == "__main__":
    main()
