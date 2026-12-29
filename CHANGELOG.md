# Changelog

## 0.1.3 (2026-12-29)
- Ready for Anthropic's plugin directory: a plugin icon, a marketplace description, and the README
  banner as a Markdown image. `claude plugin validate` reports no directory findings.

## 0.1.2 (2026-12-29)
- Fix: robots.txt checks now follow Google's rules (RFC 9309): `*` and `$` wildcards, only the most
  specific user-agent group applies, the longest rule wins, and Allow wins a tie. The old checker
  (`urllib.robotparser`) ignored wildcards, so rules like `Disallow: /*/tree/` were treated as allowed.
- Security: robots.txt wildcards are matched without regex backtracking, so a hostile file can't hang
  a run; robots.txt is capped at 500 KiB (Google's limit) and rules at 2,048 characters. Agents in
  one group share a single rule list, so memory grows with the file, not with agents x rules.
- README: a definition up front, question-style headings, a comparison of approaches, and a table of
  all 15 Search Console reasons with what each means and its usual fix.
- A 1280×640 social preview image for the repository.

## 0.1.1 (2026-12-29)
- README hero banner.
- Docs: rewritten README (how it works, real results, FAQ), `CLAUDE.md` (developer rules),
  `AGENTS.md` (Codex, Cursor, Gemini CLI and other agents), `PRIVACY.md`, `CITATION.cff`, and
  `docs/` (ARCHITECTURE, COMMANDS, INSTALLATION, TROUBLESHOOTING).
- Security (also shipped in the v0.1.0 tag): decompressed bodies are capped; sitemaps are parsed
  with DTDs and entities refused; sitemaps get Google's 50 MB limit instead of the 3 MB page cap.
- CI: Python 3.9 on macOS, 3.10 and 3.13 on Ubuntu and macOS.

## 0.1.0 (2026-12-29)
- First release: ingest (GSC zip/CSV/pasted text), live check, grouping, state with resumable
  phases and `--expect` verification, reports (ANALYSIS, per-reason CSVs, FIXES, GSC checklist).
- Playbooks for 15 GSC reasons, stack fix map (Next.js, WordPress, static, server/CDN), Google limits.
