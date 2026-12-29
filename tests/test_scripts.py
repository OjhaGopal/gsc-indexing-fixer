"""End-to-end tests against a local fixture site with one of each known fault.

Run from the repo root:  python3 -m unittest discover -s tests -v
"""

import contextlib
import csv
import gzip
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCRIPTS = os.path.join(os.path.dirname(__file__), "..", "skills", "gsc-indexing-fixer", "scripts")
sys.path.insert(0, os.path.abspath(SCRIPTS))

import _common  # noqa: E402
import group  # noqa: E402
import ingest  # noqa: E402
import live_check  # noqa: E402
import report  # noqa: E402
import state  # noqa: E402

WORDS = " ".join(f"word{i}" for i in range(400))
BOMB = gzip.compress(b"<html><body>" + b"0" * (40 * 1024 * 1024))  # ~40 KB on the wire, 40 MB inflated


def page(title, canonical=None, robots=None, body=WORDS):
    head = f"<title>{title}</title>"
    if canonical:
        head += f'<link rel="canonical" href="{canonical}">'
    if robots:
        head += f'<meta name="robots" content="{robots}">'
    return f"<html><head>{head}</head><body><h1>{title}</h1><p>{body}</p></body></html>"


class Site(BaseHTTPRequestHandler):
    origin = ""

    def log_message(self, *args):
        pass

    def send(self, status, body="", headers=None, ctype="text/html; charset=utf-8"):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_raw(self, status, data, headers):
        self.send_response(status)
        self.send_header("Content-Type", "text/html")
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        o, p = self.origin, self.path
        routes = {
            "/robots.txt": lambda: self.send(200, f"User-agent: *\nDisallow: /private/\nSitemap: {o}/sitemap.xml\n", ctype="text/plain"),
            "/sitemap.xml": lambda: self.send(200, '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                                   f"<url><loc>{o}/ok</loc></url><url><loc>{o}/gone</loc></url>"
                                                   f"<url><loc>{o}/chain-start</loc></url></urlset>", ctype="application/xml"),
            "/ok": lambda: self.send(200, page("OK", canonical=f"{o}/ok")),
            "/chain-start": lambda: self.send(301, headers={"Location": "/chain-mid"}),
            "/chain-mid": lambda: self.send(301, headers={"Location": f"{o}/ok"}),
            "/slash": lambda: self.send(301, headers={"Location": "/slash/"}),
            "/slash/": lambda: self.send(200, page("Slash", canonical=f"{o}/slash")),
            "/loop-a": lambda: self.send(301, headers={"Location": "/loop-b"}),
            "/loop-b": lambda: self.send(301, headers={"Location": "/loop-a"}),
            "/noindex-meta": lambda: self.send(200, page("NI", canonical=f"{o}/noindex-meta", robots="noindex, follow")),
            "/noindex-header": lambda: self.send(200, page("NH", canonical=f"{o}/noindex-header"), headers={"X-Robots-Tag": "noindex"}),
            "/list?from=nav": lambda: self.send(200, page("List", canonical=f"{o}/list")),
            "/soft": lambda: self.send(200, page("Page not found", body="Sorry, nothing here.")),
            "/private/page": lambda: self.send(200, page("Private", robots="noindex")),
            "/temp": lambda: self.send(307, headers={"Location": "/ok"}),
            "/boom": lambda: self.send(500, "oops"),
            "/static/app.js": lambda: self.send(200, "console.log(1)", ctype="application/javascript"),
            "/link-canon": lambda: self.send(200, page("LC"), headers={"Link": f'<{o}/ok>; rel="canonical"'}),
            "/bomb": lambda: self.send_raw(200, BOMB, {"Content-Encoding": "gzip"}),
            # DTD hidden after 8 KB of padding: a byte search of the first few KB would miss it.
            "/sitemap-dtd.xml": lambda: self.send(200, '<?xml version="1.0"?>' + "<!--" + "x" * 8192 + "-->"
                                                  '<!DOCTYPE urlset [<!ENTITY a "aaaaaaaaaa">]><urlset><url><loc>&a;</loc></url></urlset>',
                                                  ctype="application/xml"),
        }
        (routes.get(p) or (lambda: self.send(404, page("Not found"))))()


@contextlib.contextmanager
def quiet():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        yield buf


def run(module, *argv):
    with quiet() as buf:
        module.main(list(argv))
    return json.loads(buf.getvalue())


class FixtureCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        Site.origin = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.origin = Site.origin
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = os.path.join(self.tmp.name, "gsc-fix")
        run(state, "--workspace", self.ws, "init", "--site", self.origin)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def load(self):
        return _common.load_state(self.ws)


class TestReasonMatching(unittest.TestCase):
    def test_filenames_and_labels(self):
        cases = {
            "404-not-found": "not-found-404", "Soft 404": "soft-404", "page-with-redirect": "page-with-redirect",
            "Redirect error": "redirect-error", "crawled-not-indexed": "crawled-not-indexed",
            "discovered-not-indexed": "discovered-not-indexed", "alternate-proper-canonical": "alternate-canonical",
            "duplicate-without-canonical": "duplicate-no-canonical",
            "google-chose-different-canonical": "google-chose-different-canonical",
            "Excluded by ‘noindex’ tag": "excluded-noindex", "Blocked by robots.txt": "blocked-robots",
            "Server error (5xx)": "server-error-5xx", "Blocked due to access forbidden (403)": "blocked-403",
            "Blocked due to other 4xx issue": "blocked-4xx", "random-export": None,
        }
        for text, want in cases.items():
            self.assertEqual(_common.match_reason(text), want, text)


class TestRobots(unittest.TestCase):
    """Google's robots.txt rules. urllib.robotparser ignores `*` and `$`, so it got these wrong."""

    TEXT = """
User-agent: *
Disallow: /*/tree/
Disallow: /search$
Disallow: /private/
Allow: /private/public-page
Disallow: /*.pdf$

User-agent: Googlebot-Image
Disallow: /

User-agent: Googlebot
User-agent: Bingbot
Crawl-delay: 1
Disallow: /tmp/
Allow: /tmp/ok
Disallow: /tmp/ok$
"""

    def setUp(self):
        self.rb = live_check.Robots(self.TEXT)

    def ok(self, ua, path):
        return self.rb.can_fetch(ua, "https://ex.com" + path)

    def test_wildcards_and_end_anchor(self):
        self.assertFalse(self.ok("OAI-SearchBot", "/user/repo/tree/main/docs"))
        self.assertTrue(self.ok("OAI-SearchBot", "/user/repo/blob/main/README.md"))
        self.assertFalse(self.ok("OAI-SearchBot", "/search"))
        self.assertTrue(self.ok("OAI-SearchBot", "/search/advanced"))
        self.assertFalse(self.ok("OAI-SearchBot", "/files/report.pdf"))
        self.assertTrue(self.ok("OAI-SearchBot", "/files/report.pdf?v=2"))

    def test_longest_match_wins_and_allow_wins_ties(self):
        self.assertFalse(self.ok("OAI-SearchBot", "/private/x"))
        self.assertTrue(self.ok("OAI-SearchBot", "/private/public-page"))
        # "Allow: /tmp/ok" (7 chars) vs "Disallow: /tmp/ok$" (8 chars): the longer rule wins.
        self.assertFalse(self.ok("Googlebot", "/tmp/ok"))
        self.assertTrue(self.ok("Googlebot", "/tmp/ok/more"))

    def test_most_specific_group_only(self):
        # Googlebot has its own group, so the * group's rules don't apply to it.
        self.assertTrue(self.ok("Googlebot", "/private/x"))
        self.assertFalse(self.ok("Googlebot", "/tmp/x"))
        self.assertTrue(self.ok("Bingbot", "/user/repo/tree/main"))
        self.assertFalse(self.ok("Googlebot-Image", "/anything"))

    def test_hostile_wildcards_finish_fast(self):
        # A regex translation backtracks exponentially on this; a hostile robots.txt could hang the run.
        rb = live_check.Robots("User-agent: *\nDisallow: /" + "*a" * 30 + "*b$\nDisallow: /x**y\n")
        start = time.monotonic()
        self.assertTrue(rb.can_fetch("Googlebot", "https://ex.com/" + "a" * 5000))
        self.assertFalse(rb.can_fetch("Googlebot", "https://ex.com/x/any/y"))
        self.assertLess(time.monotonic() - start, 0.5)

    def test_many_agents_share_one_rule_list(self):
        # 3,000 agents x 3,000 rules must store 3,000 rules, not 9 million copies.
        text = "".join(f"User-agent: bot{i}\nUser-agent: bot{i}\n" for i in range(3000))
        text += "".join(f"Disallow: /p{i}/\n" for i in range(3000))
        rb = live_check.Robots(text)
        lists = {id(lst): lst for lsts in rb.groups.values() for lst in lsts}
        self.assertEqual(sum(len(lst) for lst in lists.values()), 3000)
        self.assertTrue(all(len(lsts) == 1 for lsts in rb.groups.values()))  # duplicates skipped
        self.assertFalse(rb.can_fetch("bot7", "https://ex.com/p42/x"))

    def test_empty_or_missing_file_allows_everything(self):
        self.assertTrue(live_check.Robots("").can_fetch("Googlebot", "https://ex.com/a"))
        self.assertTrue(live_check.Robots("User-agent: *\nDisallow:\n").can_fetch("Googlebot", "https://ex.com/a"))


class TestIngest(FixtureCase):
    def test_csv_pasted_and_zip(self):
        o = self.origin
        csv_path = self.write("404-not-found.csv", f"url,last_crawled\n{o}/gone,2026-12-01\n{o}/gone,2026-12-02\nhttps://evil.example/x,2026-12-01\n")
        txt_path = self.write("crawled.txt", f"URL\tLast crawled\n{o}/ok\t2026-12-03\n{o}/soft  Dec 4, 2026\n")
        zip_path = os.path.join(self.tmp.name, "export.zip")
        with zipfile.ZipFile(zip_path, "w") as z:
            z.writestr("Table.csv", f"URL,Last crawled\n{o}/chain-start,2026-11-30\n")
            z.writestr("Metadata.csv", "Property,Value\nIssue,Page with redirect\n")
        out = run(ingest, "--workspace", self.ws, csv_path, txt_path, zip_path)
        files = {os.path.basename(f["file"]): f for f in out["files"]}
        self.assertEqual(files["404-not-found.csv"]["added"], 1)
        self.assertEqual(files["404-not-found.csv"]["duplicates"], 1)
        self.assertEqual(files["404-not-found.csv"]["skipped_other_host"], 1)
        self.assertEqual(files["crawled.txt"]["reason"], "crawled-not-indexed")
        self.assertEqual(files["crawled.txt"]["added"], 2)
        self.assertEqual(files["export.zip"]["reason"], "page-with-redirect")
        s = self.load()
        self.assertEqual(s["items"][f"not-found-404|{o}/gone"]["last_crawled"], "2026-12-02")
        self.assertEqual(s["items"][f"crawled-not-indexed|{o}/soft"]["last_crawled"], "Dec 4, 2026")
        self.assertEqual(s["phase"], "analyse")

    def test_unknown_reason_is_reported_not_guessed(self):
        path = self.write("export.csv", f"url\n{self.origin}/ok\n")
        out = run(ingest, "--workspace", self.ws, path)
        self.assertEqual(out["files"][0]["error"], "unknown_reason")
        self.assertEqual(self.load()["items"], {})


class TestLiveCheck(FixtureCase):
    PATHS = ["/ok", "/chain-start", "/slash", "/loop-a", "/noindex-meta", "/noindex-header", "/list?from=nav",
             "/soft", "/gone", "/private/page", "/temp", "/boom", "/static/app.js", "/link-canon"]

    def test_detects_each_fault(self):
        o = self.origin
        path = self.write("crawled.txt", "\n".join(o + p for p in self.PATHS))
        run(ingest, "--workspace", self.ws, path)
        out = run(live_check, "--workspace", self.ws, "--rps", "0", "--workers", "4")
        self.assertEqual(out["checked"], len(self.PATHS))
        live = self.load()["live"]
        L = lambda p: live[o + p]  # noqa: E731
        F = lambda p: set(L(p)["flags"])  # noqa: E731

        self.assertEqual((L("/ok")["final_status"], L("/ok")["canonical"]), (200, o + "/ok"))
        self.assertTrue(L("/ok")["in_sitemap"])
        self.assertFalse({"canonical_other", "canonical_missing", "thin", "noindex_meta"} & F("/ok"))

        self.assertEqual((L("/chain-start")["hops"], L("/chain-start")["final_url"]), (2, o + "/ok"))
        self.assertIn("redirect_chain", F("/chain-start"))
        self.assertIn("sitemap_lists_non_canonical", F("/chain-start"))
        self.assertIn("canonical_other", F("/slash"))
        self.assertIn("redirect_loop", F("/loop-a"))
        self.assertIn("noindex_meta", F("/noindex-meta"))
        self.assertIn("noindex_header", F("/noindex-header"))
        self.assertIn("canonical_other", F("/list?from=nav"))
        self.assertIn("soft404_suspect", F("/soft"))
        self.assertIn("not_found", F("/gone"))
        self.assertIn("sitemap_lists_non_canonical", F("/gone"))
        self.assertTrue({"robots_blocked", "noindex_hidden_by_robots"} <= F("/private/page"))
        self.assertIn("temporary_redirect", F("/temp"))
        self.assertIn("server_error", F("/boom"))
        self.assertIn("not_a_page", F("/static/app.js"))
        self.assertEqual(L("/link-canon")["canonical"], o + "/ok")

        groups = run(group, "--workspace", self.ws, "--min-size", "1")
        sigs = {g["signature"] for gs in groups["by_reason"].values() for g in gs}
        for want in ("200", "301->200 chain", "301->200 slash canon~slash", "redirect-loop", "200 noindex",
                     "?from 200 canon~noquery", "200 no-canonical soft404?", "404", "500", "asset", "307->200 temp"):
            self.assertIn(want, sigs)

    def test_gzip_bomb_is_capped(self):
        run(ingest, "--workspace", self.ws, self.write("soft-404.csv", f"url\n{self.origin}/bomb\n"))
        run(live_check, "--workspace", self.ws, "--rps", "0", "--no-sitemap")
        res = self.load()["live"][self.origin + "/bomb"]
        self.assertLessEqual(res["html_bytes"], live_check.MAX_BYTES)
        self.assertIn("html_over_2mb", res["flags"])

    def test_sitemap_with_dtd_is_refused(self):
        run(ingest, "--workspace", self.ws, self.write("soft-404.csv", f"url\n{self.origin}/ok\n"))
        run(live_check, "--workspace", self.ws, "--rps", "0", "--sitemap", self.origin + "/sitemap-dtd.xml")
        sitemaps = self.load()["site_checks"]["sitemaps"]
        self.assertIn("DTD", sitemaps[0]["error"])
        self.assertEqual(self.load()["site_checks"]["sitemap_url_count"], 0)

    def test_junk_url_from_gsc_does_not_crash(self):
        # GSC really reports URLs like this; urllib refuses them unless percent-encoded.
        junk = f"{self.origin}/|2026-12-14T18:30:00 00:00"
        run(ingest, "--workspace", self.ws, self.write("404-not-found.csv", f"url\n{junk}\n{self.origin}/ok\n"))
        out = run(live_check, "--workspace", self.ws, "--rps", "0")
        self.assertEqual(out["checked"], 2)
        self.assertEqual(self.load()["live"][junk]["final_status"], 404)

    def test_base_rewrite_and_host_guard(self):
        s = self.load()
        s["site"] = "https://www.example.com"
        s["items"]["crawled-not-indexed|https://www.example.com/ok"] = {
            "reason": "crawled-not-indexed", "url": "https://www.example.com/ok", "last_crawled": None, "group": None}
        _common.save_state(self.ws, s)
        run(live_check, "--workspace", self.ws, "--rps", "0", "--base", self.origin)
        res = self.load()["live"]["https://www.example.com/ok"]
        self.assertEqual(res["requested"], self.origin + "/ok")
        self.assertEqual(res["final_status"], 200)
        self.assertNotIn("canonical_other", res["flags"])  # same path counts as self on a dev server


class TestGrouping(FixtureCase):
    def seed(self, reason, paths, live):
        s = self.load()
        for p in paths:
            u = "https://ex.com" + p
            s["items"][f"{reason}|{u}"] = {"reason": reason, "url": u, "last_crawled": None, "group": None}
            s["live"][u] = dict(live, final_url=u)
        s["site"] = "https://ex.com"
        _common.save_state(self.ws, s)

    def test_deepest_shared_prefix_wins(self):
        live404 = {"status": 404, "final_status": 404, "hops": 0, "flags": ["not_found"], "chain": [404]}
        self.seed("not-found-404", ["/api/kb/a", "/api/kb/b", "/api/kb/c", "/blog/x", "/blog/y", "/old.php"], live404)
        out = run(group, "--workspace", self.ws)
        pats = {g["pattern"]: g["count"] for g in out["by_reason"]["not-found-404"]}
        self.assertEqual(pats, {"/api/kb/*": 3, "/*": 3})

    def test_same_signature_collapses_to_few_groups(self):
        live = {"status": 301, "final_status": 200, "hops": 1, "flags": [], "chain": [301, 200]}
        paths = [f"/{top}/{sub}/page{i}" for top in "abcdefgh" for sub in ("x", "y") for i in range(3)]
        self.seed("not-found-404", paths, live)
        out = run(group, "--workspace", self.ws)
        self.assertEqual([g["count"] for g in out["by_reason"]["not-found-404"]], [48])

    def test_same_slug_under_other_path_in_sitemap(self):
        live = {"status": 200, "final_status": 200, "hops": 0, "flags": [], "chain": [200], "in_sitemap": False}
        self.seed("google-chose-different-canonical", ["/kb/old-cat/article-1"], live)
        s = self.load()
        s["live"]["https://ex.com/kb/old-cat/article-1"]["canonical"] = "https://ex.com/kb/old-cat/article-1"
        s["sitemap_urls"] = ["https://ex.com/kb/new-cat/article-1"]
        _common.save_state(self.ws, s)
        out = run(group, "--workspace", self.ws)
        self.assertEqual(out["by_reason"]["google-chose-different-canonical"][0]["signature"], "200 sitemap-has-other-path")

    def test_regroup_keeps_classified_groups(self):
        live = {"status": 404, "final_status": 404, "hops": 0, "flags": [], "chain": [404]}
        self.seed("not-found-404", ["/a/1", "/a/2", "/a/3"], live)
        gid = run(group, "--workspace", self.ws)["by_reason"]["not-found-404"][0]["id"]
        run(state, "--workspace", self.ws, "set-group", gid, "--fix-type", "auto_fix")
        out = run(group, "--workspace", self.ws, "--regroup")
        self.assertEqual(out["grouped_items"], 0)
        self.assertEqual(self.load()["groups"][gid]["status"], "analysed")


class TestStateAndReports(FixtureCase):
    def test_classify_fix_verify_report(self):
        o = self.origin
        run(ingest, "--workspace", self.ws, self.write("page-with-redirect.csv", f"url\n{o}/chain-start\n{o}/temp\n"))
        run(ingest, "--workspace", self.ws, self.write("404-not-found.csv", f"url\n{o}/gone\n"))
        run(live_check, "--workspace", self.ws, "--rps", "0")
        run(group, "--workspace", self.ws, "--min-size", "1")
        s = self.load()
        chain = next(g for g in s["groups"].values() if "chain" in g["signature"])
        gone = next(g for g in s["groups"].values() if g["reason"] == "not-found-404")

        with self.assertRaises(SystemExit):
            run(state, "--workspace", self.ws, "set-group", chain["id"], "--expect", "colour=blue")

        run(state, "--workspace", self.ws, "set-group", chain["id"], "--fix-type", "auto_fix", "--bucket", "rank",
            "--proposed-fix", "Point the redirect straight at /ok", "--expect", "status=301|308, final_status=200, hops<=1")
        run(state, "--workspace", self.ws, "set-group", gone["id"], "--fix-type", "auto_fix", "--bucket", "remove",
            "--expect", "status=404|410, in_sitemap=false")
        nxt = run(state, "--workspace", self.ws, "next")
        self.assertIn(nxt["next"]["id"], (chain["id"], gone["id"]))

        for gid in (chain["id"], gone["id"]):
            run(state, "--workspace", self.ws, "set-group", gid, "--status", "fixed", "--add-fix-ref", "abc123")
        res = {r["group"]: r for r in run(state, "--workspace", self.ws, "verify")}
        # Nothing really changed on the fixture site, so both must fail the re-check.
        self.assertEqual(res[chain["id"]]["status"], "regressed")
        self.assertEqual(res[chain["id"]]["failures"][0]["got"], 2)
        self.assertEqual(res[gone["id"]]["status"], "regressed")  # /gone is still in the sitemap

        run(state, "--workspace", self.ws, "set-group", gone["id"], "--expect", "status=404|410")
        self.assertEqual(run(state, "--workspace", self.ws, "verify", "--group", gone["id"])[0]["status"], "verified")

        out = run(report, "--workspace", self.ws)
        names = {os.path.basename(p) for p in out["written"]}
        self.assertTrue({"ANALYSIS.md", "FIXES.md", "GSC-CHECKLIST.md", "page-with-redirect.csv", "not-found-404.csv"} <= names)
        with open(os.path.join(self.ws, "GSC-CHECKLIST.md"), encoding="utf-8") as f:
            checklist = f.read()
        self.assertIn("failed the live re-check", checklist)
        self.assertIn('"Not found (404)" > **Validate fix**', checklist)
        with open(os.path.join(self.ws, "analysis", "not-found-404.csv"), encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["status"], "verified")

    def test_init_refuses_to_overwrite(self):
        with self.assertRaises(SystemExit):
            run(state, "--workspace", self.ws, "init", "--site", self.origin)

    def test_split_and_merge(self):
        s = self.load()
        for p in ("/a/1", "/a/2", "/b/1"):
            u = self.origin + p
            s["items"][f"soft-404|{u}"] = {"reason": "soft-404", "url": u, "last_crawled": None, "group": None}
        _common.save_state(self.ws, s)
        gid = run(group, "--workspace", self.ws, "--min-size", "5")["by_reason"]["soft-404"][0]["id"]
        new = run(state, "--workspace", self.ws, "split-group", gid, "--match", "/b/")["new"]
        self.assertEqual(new["count"], 1)
        merged = run(state, "--workspace", self.ws, "merge-groups", gid, new["id"])
        self.assertEqual(merged["count"], 3)
        self.assertTrue(all(it["group"] == gid for it in self.load()["items"].values()))


if __name__ == "__main__":
    unittest.main()
