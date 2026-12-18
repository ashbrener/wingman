# Tasks: A review-round cap

- [X] T001 Confirm the hook never reads `WINGMAN_MODE` (only README and the
  review-loop skill, from #18) and that no spec defines it.
- [X] T002 Hook: resolve mode and cap; fingerprint the diff; `_wingman_gate`
  (off, cap incl. a running review, unchanged diff); one-line skips.
- [X] T003 Hook: background PR/draft gate via `gh pr list --state open --json
  number,isDraft`; reuse its PR number in the CI block.
- [X] T004 Hook: one in-flight marker per review, written before launch,
  claimed with the review's pid, removed only by that review; the gate
  counts all live ones.
- [X] T005 Writer: `diff_sha` per round; park and restore other branches;
  `convergence.mode` / `max_rounds`; `[ROUND CAP]` notice.
- [X] T006 `scripts/verify-round-cap.py` under bash 3.2 and 5, `-u`, and
  `set -euo pipefail`; found and fixed D7.
- [X] T007 `verify-prompt-delivery.py` follows the new launch lines.
- [X] T008 Installer: case-insensitive markers, refuse unterminated blocks,
  back up before rewriting; install-smoke scenarios for both.
- [X] T009 Marker 7 → 8; history; CI; README (What's new in v8, configuration);
  review-loop skill.
- [X] T010 Review fixes: overlapping reviews counted (test: strict caps 4
  quick pushes at 2, advisory 3 at 1); diff computed only after mode and cap
  pass, with `--no-textconv`; wrong-shape ledger started fresh; one line per
  push with config warnings; installer backups under `.git/wingman-backups/`;
  README notes that the first push before a PR is not reviewed.
