# Commands reference

All scripts live in `skills/gsc-indexing-fixer/scripts/`. Run them as `python3 <script>.py`. Every
script takes `--workspace DIR` (default `gsc-fix`), prints JSON on stdout and progress on stderr,
and exits non-zero with an `error:` message on failure. `--help` works on all of them.

In Claude Code you normally don't type these: the skill runs them. They're listed here for
debugging, other agents, and contributors.

## state.py: workspace and decisions

| Command | Does |
|---|---|
| `init --site URL [--property P] [--repo PATH] [--stack S] [--force]` | Creates `state.json`. Detects the stack from the repo and whether claude-seo is installed. Refuses to overwrite without `--force` |
| `show [--reason SLUG] [--group ID] [--limit N] [--json]` | Summary by reason, group list, or one group with its live results |
| `phase setup\|analyse\|review\|fix\|verify\|done` | Records the current phase (what resume reads) |
| `set-group ID [options]` | Records a decision on a group (options below) |
| `merge-groups TARGET ID [ID ...]` | Merges groups of the **same reason** into TARGET |
| `split-group ID --match REGEX [--label L]` | Moves the URLs matching REGEX into a new group |
| `next` | The highest-priority, largest `auto_fix` group still to do (`analysed` or `regressed`) |
| `verify [--group ID]` | Checks the latest live results against each fixed group's `--expect`; marks it `verified` or `regressed` |

`set-group` options: `--label`, `--bucket rank|noindex|remove`, `--fix-type auto_fix|needs_human|no_action`,
`--root-cause`, `--proposed-fix`, `--expect`, `--status pending|analysed|fixed|verified|regressed|skipped`,
`--priority N` (0 = site-wide blocker, default 5), `--notes`, `--add-fix-ref SHA_OR_FILE`.
Setting a fix type on a `pending` group moves it to `analysed`.

### `--expect` language

Comma-separated predicates that must all hold for every URL in the group. `|` means "any of".

| Field | Values | Example |
|---|---|---|
| `status` | first response status | `status=301\|308` |
| `final_status` | status after redirects | `final_status=200` |
| `hops` | number of redirects | `hops<=1` |
| `canonical` | `self`, `missing`, or a URL | `canonical=self` |
| `noindex` | `true` / `false` (meta or X-Robots-Tag) | `noindex=false` |
| `in_sitemap` | `true` / `false` | `in_sitemap=false` |
| `robots` | `allowed` / `blocked` (robots.txt, for Googlebot) | `robots=allowed` |
| `final_url` | a URL | `final_url=https://example.com/new` |
| `words` | visible word count | `words>=300` |

Operators: `=`, `!=`, `<=`, `>=`. Typos are rejected when you set them.

## ingest.py: load exports

`ingest.py [--reason SLUG] [--exclude GLOB] INPUT [INPUT ...]`

Inputs: a GSC export `.zip` (Table.csv + Metadata.csv), a `.csv`/`.tsv` with a URL column, a `.txt` of pasted
table text, or a folder of these. The reason comes from `--reason`, else Metadata.csv, else the file name.
Files with no identifiable reason are reported as `unknown_reason` and skipped. URLs on other hosts are skipped.
Re-ingesting the same URL updates its last-crawled date.

Reason slugs: `not-found-404`, `soft-404`, `page-with-redirect`, `redirect-error`, `excluded-noindex`,
`blocked-robots`, `alternate-canonical`, `duplicate-no-canonical`, `google-chose-different-canonical`,
`crawled-not-indexed`, `discovered-not-indexed`, `server-error-5xx`, `blocked-401`, `blocked-403`, `blocked-4xx`.

## live_check.py: what each URL returns now

| Option | Default | Does |
|---|---|---|
| `--reason SLUG` / `--group ID` / `--group-status S` | all | Choose which URLs to check (`--group-status fixed` after deploying) |
| `--only-unchecked` | off | Skip URLs that already have a result (resume) |
| `--base ORIGIN` | none | Check against this origin instead, e.g. `http://localhost:3000`. Same path counts as a self canonical |
| `--allow-host HOST` | none | Extra host that may be fetched (staging) |
| `--sitemap URL` / `--no-sitemap` | from robots.txt, else `/sitemap.xml` | Sitemap sources; sitemap indexes are followed |
| `--rps N` / `--workers N` | 3 / 4 | Rate limit and concurrency |
| `--timeout S` | 20 | Per request |
| `--ua default\|googlebot` | default | User-Agent (googlebot is for comparison only) |
| `--limit N` / `--save-every N` | none / 100 | Batch size; how often to checkpoint |

### Flags it sets

| Flag | Meaning |
|---|---|
| `redirect_chain`, `redirect_loop`, `redirect_too_long`, `temporary_redirect`, `redirects_offsite` | Redirect problems |
| `not_found`, `gone`, `server_error`, `auth_blocked`, `client_error`, `fetch_error` | Final status |
| `canonical_other`, `canonical_missing`, `canonical_conflict` | Canonical doesn't match the final URL / is missing / `<link>` and header disagree |
| `noindex_meta`, `noindex_header` | noindex in meta robots/googlebot or `X-Robots-Tag` |
| `robots_blocked`, `noindex_hidden_by_robots` | Disallowed for Googlebot; noindex that Google can't see |
| `sitemap_lists_non_canonical` | Listed in the sitemap but redirects, isn't 200, is noindex or canonicalises elsewhere |
| `soft404_suspect`, `thin`, `client_rendered_suspect` | Content signals (very few words, an error-like title, an empty shell with many scripts) |
| `html_over_2mb`, `not_a_page` | Over Googlebot's 2 MB read limit; JS/CSS/image/font/media asset |

Site-wide results (`robots.txt` status, sitemap files and errors) go to `state.json` → `site_checks`.

## group.py: cluster URLs

`group.py [--reason SLUG] [--min-size 3] [--max-groups 6] [--regroup]`

Groups URLs by reason + live signature + folder, choosing the deepest folder level that keeps each
signature to `--max-groups` groups. Folders with fewer than `--min-size` URLs fall into `/*`.
`--regroup` drops groups nobody has classified yet and groups their URLs again.
Signature parts are explained in [`references/gsc-reasons.md`](../skills/gsc-indexing-fixer/references/gsc-reasons.md).

## report.py: write the reports

`report.py [--only analysis|fixes|checklist]` writes `ANALYSIS.md`, `analysis/<reason>.csv`, `FIXES.md` and
`GSC-CHECKLIST.md`. It only reads `state.json`, so it's safe to re-run any time.
