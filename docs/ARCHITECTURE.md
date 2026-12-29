# Architecture

## Overview

Two layers, like most Claude Code skills:

- **Judgement** (`SKILL.md` + `references/`): what each GSC reason means, how to classify a group, where a
  fix lives in each stack, and when to stop and ask. The agent reads these.
- **Mechanics** (`scripts/`): ingesting exports, fetching URLs, grouping, state, reports, and verification.
  These are deterministic, run the same on every machine, and keep thousands of URLs out of the
  conversation. The agent reads their JSON summaries, not raw pages.

```
skills/gsc-indexing-fixer/
├── SKILL.md                    workflow + hard rules (phases 0–3)
├── references/
│   ├── gsc-reasons.md          playbook per GSC reason, signature cheat-sheet
│   ├── stack-fixes.md          fix type → Next.js / WordPress / static / server-CDN location
│   └── google-limits.md        quotas and facts, confirmed vs unconfirmed, "last verified"
└── scripts/
    ├── _common.py              reason registry, URL normalisation, host guard, atomic state I/O
    ├── state.py                init/show/phase/set-group/merge/split/next/verify
    ├── ingest.py               zip / CSV / pasted text → items
    ├── live_check.py           HTTP checks → live results + site_checks
    ├── group.py                items + live → groups
    └── report.py               state → ANALYSIS / CSVs / FIXES / CHECKLIST
```

## state.json

The single source of truth. Every script loads it, changes its own part, and saves it atomically
(a temp file, then rename). That's what makes runs resumable and lets the agent stop anywhere.

| Key | Written by | Holds |
|---|---|---|
| `site`, `property`, `repo`, `stack`, `claude_seo_inspect` | `state.py init` | Setup answers and detection results |
| `phase` | `state.py phase` (ingest moves setup → analyse) | Where to resume |
| `items` | `ingest.py` | `"<reason>\|<url>"` → reason, URL, last crawled, group, source file |
| `live` | `live_check.py` | URL → status, chain, final URL, canonical, robots, sitemap, content, flags |
| `site_checks`, `sitemap_urls` | `live_check.py` | robots.txt per origin, sitemap files/errors, the sitemap URL set |
| `groups` | `group.py`, then `state.py` | ID → reason, pattern, signature, URLs, bucket, fix type, cause, fix, expect, status, fix refs |
| `exports`, `log` | all | Audit trail |

A URL can appear under more than one reason (items are keyed by reason + URL), but it has one live
result. Groups never span reasons, because each reason is validated separately in GSC.

## Data flow

```
exports ──ingest──▶ items ──live_check──▶ live ──group──▶ groups ──(agent classifies)──▶ decisions
                                                                         │
                         fix on branch ◀── state.py next ◀───────────────┘
                              │
                     live_check --base dev ──▶ state.py verify --group ──▶ commit, status=fixed
                              │
               deploy ──▶ live_check --group-status fixed ──▶ state.py verify ──▶ report.py
```

## Grouping

1. **Signature:** a short string describing what the live check saw, e.g. `301->200 slash canon~slash`,
   `?from 200 canon~noquery`, `200 sitemap-has-other-path`. URLs with the same reason and signature
   almost always share a cause.
2. **Folder split:** inside one reason + signature, split by path prefix at the deepest level that still
   yields at most `--max-groups` groups. Small folders merge into `/*`. This finds template-level groups
   (`/support/knowledge-base/*`, `/careers/open-positions/*`) without breaking one decision into 100 pieces.
3. **The agent refines:** it names groups, merges ones that share a cause, and splits mixed ones. Signatures
   can't see everything: two pages can both be a clean `200` while only one has a content problem.

## Verification

Every `auto_fix` group carries an `--expect`: the observable end state (e.g.
`status=301|308, final_status=200, hops<=1`). `state.py verify` checks the latest live results against it,
first on a dev server (`--base`) before committing, then on production after deploying. A group is
`verified` only when every checked URL passes. The GSC report isn't used for this, because it lags
by days or weeks.

## Design principles

1. **Template first:** fix the source that generates a group, not each URL.
2. **Analysis before action:** Phase 1 can't touch code, and the user approves before Phase 2.
3. **Live truth:** decisions come from what URLs return today. GSC is the input, not the judge.
4. **Least privilege:** fetches only the user's own host, rate-limited, with capped and safely parsed bodies.
5. **No dependencies:** standard library only, so a public skill installs without a package manager.
6. **Honest limits:** what Google offers no API for goes in a checklist for the person.

## Extension points

- **A new GSC reason:** add it to `REASONS` in `_common.py` (specific patterns before generic ones), add a
  playbook section to `gsc-reasons.md`, and add it to `WORK_ORDER` in `report.py` plus a matching test.
- **A new stack:** add markers to `STACK_MARKERS` in `state.py` and a column or trap to `stack-fixes.md`.
- **A new live signal:** set a flag in `live_check.check_url`, surface it in `group.signature` if it should split
  groups, document it in `docs/COMMANDS.md`, and add a fixture route plus a test.
