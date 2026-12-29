#!/usr/bin/env python3
"""Load Google Search Console "Page indexing" exports into the workspace.

Accepts, per input:
  * the .zip GSC downloads from a reason's drill-down (Table.csv + Metadata.csv),
  * a .csv with a URL column (GSC's "URL,Last crawled" or any sheet with a url column),
  * a .txt of text pasted from the GSC table ("URL  Last crawled" lines),
  * a directory, which is scanned for the above.

The GSC reason comes from --reason, else Metadata.csv, else the file name. If none of
those identify it, the file is reported as `unknown_reason` and skipped; re-run with --reason.

  ingest.py [--workspace gsc-fix] [--reason SLUG] [--exclude GLOB] INPUT [INPUT ...]
"""

import argparse
import csv
import fnmatch
import io
import os
import re
import shutil
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (DEFAULT_WORKSPACE, REASON_NAMES, emit, host_allowed, item_key,  # noqa: E402
                     load_state, match_reason, now_iso, save_state, ws_path)

URL_RX = re.compile(r"https?://[^\s,\"'<>]+")
DATE_RX = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b|\b(\w{3} \d{1,2}, \d{4})\b")
URL_HEADERS = {"url", "urls", "page", "address", "loc", "top pages", "pages"}
DATE_HEADERS = {"last crawled", "last_crawled", "lastcrawled", "last crawl", "crawled"}


def parse_csv_text(text):
    """Rows of (url, last_crawled) from CSV text; falls back to regex if no URL header."""
    text = text.lstrip("﻿")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows = list(reader)
    if not rows:
        return []
    header = [h.strip().lower() for h in rows[0]]
    ui = next((i for i, h in enumerate(header) if h in URL_HEADERS), None)
    di = next((i for i, h in enumerate(header) if h in DATE_HEADERS), None)
    if ui is None:
        return parse_pasted_text(text)
    out = []
    for r in rows[1:]:
        if ui < len(r) and URL_RX.match(r[ui].strip()):
            out.append((r[ui].strip(), r[di].strip() if di is not None and di < len(r) else None))
    return out


def parse_pasted_text(text):
    out = []
    for line in text.splitlines():
        m = URL_RX.search(line)
        if not m:
            continue
        rest = line[m.end():]
        d = DATE_RX.search(rest)
        out.append((m.group(0).rstrip(".);"), (d.group(1) or d.group(2)) if d else None))
    return out


def reason_from_metadata(text):
    """GSC's Metadata.csv is a two-column Property,Value sheet; the issue label is one value."""
    for row in csv.reader(io.StringIO(text.lstrip("﻿"))):
        for cell in row[1:] if len(row) > 1 else row:
            slug = match_reason(cell)
            if slug:
                return slug, cell.strip()
    return None, None


def read_zip(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        meta = next((n for n in names if n.lower().endswith("metadata.csv")), None)
        table = next((n for n in names if n.lower().endswith("table.csv")), None)
        if not table:
            table = next((n for n in names if n.lower().endswith(".csv") and n != meta), None)
        if not table:
            return None, None, []
        reason, label = (None, None)
        if meta:
            reason, label = reason_from_metadata(z.read(meta).decode("utf-8", "replace"))
        rows = parse_csv_text(z.read(table).decode("utf-8", "replace"))
        return reason, label, rows


def expand(inputs):
    for inp in inputs:
        if os.path.isdir(inp):
            for root, _dirs, files in os.walk(inp):
                for f in sorted(files):
                    if f.lower().endswith((".zip", ".csv", ".txt", ".tsv")):
                        yield os.path.join(root, f)
        else:
            yield inp


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workspace", default=DEFAULT_WORKSPACE)
    ap.add_argument("--reason", help=f"one of: {', '.join(REASON_NAMES)}")
    ap.add_argument("--exclude", action="append", default=[], help="glob of file names to skip")
    ap.add_argument("inputs", nargs="+")
    a = ap.parse_args(argv)

    if a.reason and a.reason not in REASON_NAMES:
        ap.error(f"--reason must be one of: {', '.join(REASON_NAMES)}")
    state = load_state(a.workspace)
    report = []
    for path in expand(a.inputs):
        name = os.path.basename(path)
        if any(fnmatch.fnmatch(name, g) for g in a.exclude):
            continue
        if not os.path.isfile(path):
            report.append({"file": path, "error": "not found"})
            continue
        label = None
        if path.lower().endswith(".zip"):
            reason, label, rows = read_zip(path)
        else:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
            rows = parse_csv_text(text) if path.lower().endswith((".csv", ".tsv")) else parse_pasted_text(text)
            reason = None
        reason = a.reason or reason or match_reason(os.path.splitext(name)[0])
        if not reason:
            report.append({"file": path, "error": "unknown_reason", "rows": len(rows)})
            continue

        added = dupes = offsite = 0
        for url, crawled in rows:
            if not host_allowed(url, state["site"]):
                offsite += 1
                continue
            key = item_key(reason, url)
            if key in state["items"]:
                dupes += 1
                if crawled:
                    state["items"][key]["last_crawled"] = crawled
                continue
            state["items"][key] = {"reason": reason, "url": url, "last_crawled": crawled,
                                   "group": None, "source": name}
            added += 1

        dest = ws_path(a.workspace, "exports", f"{reason}__{name}")
        if os.path.abspath(path) != os.path.abspath(dest):
            shutil.copyfile(path, dest)
        state["exports"].append({"file": name, "reason": reason, "gsc_label": label,
                                 "rows": len(rows), "added": added, "at": now_iso()})
        report.append({"file": path, "reason": reason, "rows": len(rows), "added": added,
                       "duplicates": dupes, "skipped_other_host": offsite})

    if state["phase"] == "setup":
        state["phase"] = "analyse"
    save_state(a.workspace, state)
    emit({"files": report, "total_items": len(state["items"]),
          "unique_urls": len({it["url"] for it in state["items"].values()})})


if __name__ == "__main__":
    main()
