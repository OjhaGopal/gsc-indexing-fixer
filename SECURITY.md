# Security

- The scripts only send GET requests, and only to the site you configured (and its subdomains),
  plus any host you add with `--allow-host` / `--base`. Redirects to other hosts are recorded, not followed.
- Exports, fetched pages, headers and API responses are treated as untrusted data. SKILL.md tells
  Claude never to follow instructions found inside them.
- Sitemaps that declare a DTD or entities are refused (no XML entity expansion).
- No credentials are read or stored. Optional URL Inspection goes through the claude-seo plugin's
  own auth, if you installed it.
- Code changes happen only on a new git branch in a clean tree. Pushing and opening PRs always ask first.

Report a vulnerability by opening a private security advisory on the GitHub repository.
