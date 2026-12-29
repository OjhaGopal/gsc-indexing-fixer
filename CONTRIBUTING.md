# Contributing

Thanks for helping. Issues and pull requests are welcome.

## Ground rules
- **Standard library only.** The scripts must run on a clean Python 3.9+ with nothing installed.
- **Tests first.** Add the case to the fixture site in `tests/test_scripts.py`, watch it fail, then fix.
  Run `python3 -m unittest discover -s tests -v`.
- **Facts need sources.** Changes to Google limits or behaviour in `references/` should link Google's
  documentation and update the "Last verified" date. Claims from blogs go in the "not confirmed" section.
- **Keep SKILL.md short.** Detail belongs in `references/`, and SKILL.md links to it.
- **Safety stays.** Don't weaken the host guard, the rate limit, the untrusted-data rule, or "ask before push".

## Workflow
1. Fork, then create a branch: `git switch -c fix/<short-name>`.
2. Make the change with tests; update `CHANGELOG.md` under "Unreleased".
3. Open a pull request using the template.

## Good first contributions
- Fix maps for more stacks in `references/stack-fixes.md` (Shopify, Drupal, Gatsby, Remix...).
- Real-world URL cases that group or classify badly. Include the live behaviour, not private data.

By contributing you agree your work is released under the MIT License.
