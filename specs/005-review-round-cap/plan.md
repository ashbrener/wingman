# Implementation Plan: A review-round cap

**Branch**: `feat/review-round-cap` | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

## Decisions

- **D1 — Make the documented `WINGMAN_MODE` real, not re-document it.** #18
  defined the modes for the agent; nothing in specs 001-004 conflicts. The
  `advisory` promise of "one round per PR" becomes the hook's default cap.
- **D2 — Local checks in the foreground, network in the background.** Mode,
  cap and unchanged-diff are decided before the push returns, from the ledger
  and git, so the skip line is part of the push output. The PR and draft check
  calls `gh`. It runs at the start of the background job, so it can never
  delay or hang a push. Its PR number is reused by the CI block.
- **D3 — gh unknown means review.** Many installs have no `gh`, or a remote
  that isn't on GitHub. Skipping there would silently end reviews. The cap and
  the diff check still limit them.
- **D4 — Count per branch.** Before v8 the ledger was reset whenever another
  branch was pushed, which would also reset the cap. The writer now parks the
  other branch's ledger under `other_branches` and restores it on return. The
  top level is unchanged.
- **D5 — In-flight marker.** `.reviews/_inflight-<branch>.json` holds
  `{pid, diff_sha}` of the running review. It ends in `.json` and starts with
  `_`, like `_convergence.json`, so the installed gitignore covers it and
  `migrate-reviews.py` skips it. The job's RETURN trap removes it. A marker
  whose pid is dead is ignored.
- **D6 — Diff fingerprint.** `git diff --no-ext-diff --no-color
  <base>...HEAD | git hash-object --stdin`: no new dependency, and the same on
  BSD and GNU. Left empty when the base cannot be resolved.
- **D7 — The background job turns off errexit and pipefail for itself.** Found
  by the new verifier: under a parent hook's `set -euo pipefail`, the first
  metadata `grep` with no match killed the review before it wrote anything.
- **D8 — Installer markers.** `awk` with `tolower`/`index` replaces the sed
  range: it is case-insensitive and exits 1 on an unterminated block. It writes
  a backup before any rewrite.

## Files

```text
assets/pre-push.sample             # gates, PR gate, marker, writer fields, v8
scripts/verify-round-cap.py        # NEW: whole hook vs stand-in codex and gh
scripts/verify-prompt-delivery.py  # new launch lines; ignores _-prefixed files
scripts/install.sh                 # case-insensitive markers, refuse, backup
.github/workflows/wingman-ci.yml   # v8 stamps, new verifier, two install scenarios
README.md, skills/review-loop/SKILL.md
```
