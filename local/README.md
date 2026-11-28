# local/ — your instance data (git-ignored)

Everything in this folder except this README is ignored by git. Keep
instance-specific files here so they never end up in the public repository:

- `local/configs/*.yaml` — real permission/compliance configs
- `local/stats/` — downloaded serverinfo JSON
- `local/reports/` — generated reports
- `local/.envrc` — real `NC_URL`, users, app passwords
- `local/blocked-terms.txt` — names/domains of your instance that must never be
  committed (one per line, `#` for comments). Used by
  `scripts/check_private_terms.py`.

Use the neutral examples in `test-setup/` (GroupA, GroupB, …) when you need
something to commit.
