# Feature Specification: Codex gets the prompt, and its findings parse

**Feature Branch**: `fix/codex-prompt-and-parser`

**Created**: 2026-12-18

**Status**: Implemented

**Input**: three hook v6 runs on a consuming repo, 2026-12-18. Codex itself
reported that its exemption never arrived ("the installed Wingman v6 hook
passes exemptions through `codex review --prompt-file`, but the configured
Codex CLI (0.172.0) rejects that option"), and every artifact carried
`parsed_findings: []` while its `raw_review` listed findings.

## Context

Two defects in one path: what goes into codex, and what comes out.

**In.** The hook ran `codex review --base <base> --prompt-file <file>`. codex
has no `--prompt-file`; the call failed and the `||` fallback ran
`codex review --base <base>` with no prompt. The exemptions in
`.wingman-exemptions.yaml` and the related-path audit never reached codex, yet
the artifact listed every exemption id under `exemptions`, as if codex had
been told. codex takes review instructions as a positional prompt (`-` reads
stdin) but refuses `--base` together with a prompt (codex-cli 0.172.0: "the
argument '--base <BRANCH>' cannot be used with '[PROMPT]'").

**Out.** codex 0.17x writes each finding as

    - [P2] Ensure Codex receives the exemption — /abs/repo/.wingman.yaml:3-4
      The installed hook passes exemptions through ...

Neither parser shape (spec 002's `file | category | severity | description`,
nor the `[P1] file:line (category) - description` contract) matched it, so
`parsed_findings` was `[]`. Counts survived only through the legacy `[P1]`
grep, which counted codex's twice-printed final message twice (P2 = 10 for
five findings), pushing P2 past the stop-rule's limit of two. The
finding-id heuristic took each title's first word ("Ensure", "Make") as an id,
raising false stagnation alerts between unrelated findings.

Same failure class as specs 002 and 003: a record that claims more than
happened.

## User Scenarios & Testing

### User Story 1 - Exemptions reach codex (P1)

An author lists an exemption. On push, codex receives the Wingman prompt,
including the exemption and the base branch, and does not report the exempt
finding.

**Acceptance**: with current codex, the hook calls `codex review -` once, the
prompt (exemption id, base branch) arrives on stdin, and the artifact records
`prompt_delivered: true`.

### User Story 2 - A dropped prompt is never claimed as applied (P1)

With a codex that cannot take a prompt, the hook falls back to a plain
`--base` review and the artifact says so.

**Acceptance**: `prompt_delivered: false`, `prompt_error` holds codex's error
line, `exemptions` is `[]`, the ids are in `exemptions_not_delivered`, and a
`[PROMPT NOT DELIVERED]` notice names them. A runtime failure (for example a
401) is not retried as if it were a usage error.

### User Story 3 - Codex's titled findings parse (P1)

**Acceptance**: the recorded raw review (`tests/fixtures/codex-titled.txt`)
yields six findings, P1 then five P2, with repo-relative files, line ranges,
titles and bodies; counts are (1, 5, 0), not doubled.

### Edge Cases

- `[P0]` counts as P1 (severity `critical`).
- An en dash separator and a missing line number are accepted.
- A diff-marked line (`+- [P1] ...`) is not a finding.
- A path outside the repo root is kept as written.

## Requirements

- **FR-001**: The codex reviewer MUST receive the Wingman prompt on stdin, with
  the base branch named in the prompt.
- **FR-002**: Only a usage error (exit 2 with codex's `Usage:` text) MAY fall
  back to a prompt-less `--base` review; any other failure is recorded as a
  failed review (spec 003), not retried.
- **FR-003**: Every artifact MUST record whether the prompt was delivered. An
  exemption id MUST appear under `exemptions` only when it was.
- **FR-004**: The parser MUST recognise `[P0-3] title — path[:line[-end]]` with
  its indented body, make absolute paths under the repo root relative, and drop
  exact duplicates.
- **FR-005**: The legacy priority grep MUST count distinct lines.
- **FR-006**: The hook version marker MUST be raised (6 → 7); the artifact
  schema stays 4 (additive fields only). No new dependency.

## Success Criteria

- **SC-001**: A live run with codex 0.172.0 and an exemption covering the only
  defect reports no finding for it; without the exemption the same diff yields
  one parsed P1.
- **SC-002**: The three recorded consuming-repo artifacts re-parse to 6, 3 and
  2 findings (previously 0, 0, 0), with counts no longer doubled.
- **SC-003**: All verifiers pass in CI.

## Out of Scope

- Re-parsing artifacts already written (`scripts/migrate-reviews.py` is not
  changed).
- A category for titled findings: codex does not give one, so it is `null`.
