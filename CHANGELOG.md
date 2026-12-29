# Changelog

## 0.1.1 (2026-12-29)
- README hero banner (`assets/hero.svg`).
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
