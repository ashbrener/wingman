# Feature Specification: A review-round cap

**Feature Branch**: `feat/review-round-cap` (stacked on `fix/codex-prompt-and-parser`)

**Created**: 2026-12-18

**Status**: Implemented

**Input**: the owner wants at most one or two Wingman rounds per PR, because
later rounds are trivia. Up to hook v7 every push to a non-main branch was
reviewed. `WINGMAN_MODE` has been documented since #18 (README, review-loop
skill) as review intensity, but the hook never read it. Its `advisory` default
promised "one round per PR", and nothing enforced that.

## Context

A sibling private hook already gates reviews: review only when a PR is open and
not a draft, the product diff differs from the last round's, and fewer than N
rounds are recorded (failed runs don't count). Its force switch cannot pass the
cap. Its advice: cap at 2 and skip drafts.

`WINGMAN_MODE` has no earlier spec. #18 added it as an agent posture (docs
only), so making the hook honour it conflicts with no spec. One documented
meaning changes: `strict` was "round per push"; it is now "up to 2 rounds",
and `WINGMAN_MAX_ROUNDS` raises it.

## User Scenarios & Testing

### User Story 1 - The cap stops the trivia rounds (P1)

**Acceptance**: in advisory mode the first push of a PR is reviewed; the next
push prints `Wingman: review skipped, round cap reached (1 of 1 ...)` and
writes nothing. In strict mode the third push is skipped.

### User Story 2 - The cap is configurable, and failures don't use it up (P1)

**Acceptance**: `WINGMAN_MAX_ROUNDS` (env var, then `.wingman-max-rounds`, then
the mode default) sets the cap. Failed or missing reviews never count.
`WINGMAN_FORCE=1` cannot pass it.

### User Story 3 - No review of nothing new (P2)

**Acceptance**: a push whose diff against the base is the same as the last
counted round's (an empty commit, a rebase) is skipped. So is a diff whose
review is still running.

### User Story 4 - Drafts and branches without a PR are not reviewed (P2)

**Acceptance**: with `gh` reporting no open PR, or a draft, the push is
skipped with one line. With `gh` missing or failing, the hook cannot tell, so
the review runs.

### Edge Cases

- `WINGMAN_MODE=off` never reviews, even with `WINGMAN_FORCE=1`.
- An unknown mode or a non-numeric cap uses the default. The warning goes on
  the push's one line: appended to the skip line, or alone when the review
  goes ahead. `0` means never review.
- Switching branches keeps each branch's count (the ledger parks other
  branches under `other_branches`).
- Quick pushes with new diffs: every running review has its own in-flight
  marker, and the gate counts each live one, so N overlapping reviews count
  as N. The hook writes the marker before the review starts. The review
  claims it with its own pid and removes only its own marker when it ends.
  A marker whose process is gone is removed. A marker not yet claimed counts
  as live for one minute.
- The first push of a branch, made before its PR exists, is never reviewed
  and uses no round.
- Known limit: Wingman's block is appended to the user's pre-push hook. If
  that hook ends with its own `exit` before the block, Wingman never runs.
  This is unchanged from earlier versions.
- Known limit: artifacts are named by the second, so two reviews started in
  the same second would share a file name.
- A missing base: the diff fingerprint is empty, and an empty fingerprint
  never matches.

## Requirements

- **FR-001**: The hook MUST read `WINGMAN_MODE` (env var, then `.wingman-mode`,
  then `advisory`). `off` never reviews.
- **FR-002**: The cap MUST be `WINGMAN_MAX_ROUNDS` (env var, then
  `.wingman-max-rounds`, then 1 in advisory or 2 in strict). It MUST count only
  the branch's counted rounds plus a review still running.
- **FR-003**: The hook MUST skip a push whose `git diff <base>...HEAD`
  fingerprint equals the last counted round's, or that of a running review.
  The diff is computed only after the mode and cap checks pass.
- **FR-004**: The hook MUST skip when `gh` reports no open PR or a draft, and
  review when `gh` cannot answer. The check MUST NOT delay the push.
- **FR-005**: `WINGMAN_FORCE=1` passes FR-003 and FR-004 only.
- **FR-006**: Every skip prints exactly one `Wingman:` line and writes nothing.
  A config warning rides on that line.
- **FR-007**: The hook MUST NOT block or fail a push. It MUST work under
  bash 3.2 and under a parent's `set -euo pipefail`.
- **FR-008**: The hook version goes from 7 to 8. Schema stays 4 (additive:
  `convergence.mode`, `convergence.max_rounds`, ledger `diff_sha`,
  `other_branches`).

## Success Criteria

- **SC-001**: `scripts/verify-round-cap.py` passes under bash 3.2 and bash 5.
- **SC-002**: All existing verifiers and install-smoke pass.

## Also in this change: installer block markers

`scripts/install.sh` removed the old block with
`sed '/# --- Wingman: Codex review/,/# --- End Wingman ---/d'`. The end match
was case-sensitive. A real older (v4) hook ends its block with
`# --- end Wingman ---`. With no end found, sed deletes to the end of the file,
silently taking the user's own lines after the block (a test call, another
script). The post-commit cleanup had the same flaw, and could remove a hook
that still held user lines.

- **FR-009**: Markers MUST match case-insensitively.
- **FR-010**: A start marker with no end marker MUST be refused, with a clear
  message, a non-zero exit and the file unchanged. The post-commit cleanup
  warns and leaves the file alone.
- **FR-011**: The hook MUST be backed up to
  `<git dir>/wingman-backups/<hook>.bak-<timestamp>` (never inside a hooks
  directory that may be tracked) before
  any rewrite.

## Out of Scope

- Counting per PR number rather than per branch.
- Any change to the convergence stop-rule.
