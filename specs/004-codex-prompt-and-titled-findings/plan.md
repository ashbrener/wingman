# Implementation Plan: Codex gets the prompt, and its findings parse

**Branch**: `fix/codex-prompt-and-parser` | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

## Decisions

- **D1 — Prompt on stdin, base inside the prompt.** `codex review -` reads the
  prompt from stdin; stdin, not argv, because the prompt grows with the
  exemption list (ARG_MAX, hook v2). `--base` cannot be combined with a prompt,
  so the prompt names the base and the merge-base diff
  (`git diff <base>...HEAD`). Verified live on codex-cli 0.172.0: the prompt
  appears as the session's `user` turn and an exemption covering the only
  defect suppressed it. Rejected: `-c developer_instructions=...` alongside
  `--base` (an undocumented config key, and the prompt would ride on argv).
- **D2 — Fallback on usage errors only.** Exit 2 plus clap's `Usage: codex`
  line means this codex cannot take a prompt; the hook reruns a plain `--base`
  review. Any other non-zero exit is a real failure and is classified by the
  spec 003 rule, not hidden by a retry.
- **D3 — Delivery is recorded, not assumed.** The hook passes
  `WINGMAN_PROMPT_DELIVERED` (`true` | `false` | empty) and
  `WINGMAN_PROMPT_ERROR` to the writer, which records
  `review_outcome.prompt_delivered` / `prompt_error`, moves undelivered
  exemption ids to `exemptions_not_delivered`, and adds a notice.
- **D4 — A third parser shape, same block.** `_TITLED_LINE` sits beside
  `_FINDING_LINE` inside the single-sourced parser block. Title is greedy so
  the last dash before the path separates it; the body is the run of lines
  indented deeper than the bullet. `_parse_findings(text, root)` makes paths
  under `root` (the hook's cwd, the repo root) relative and drops exact
  duplicates.
- **D5 — Legacy grep counts distinct lines.** Identical `[Pn]` lines are one
  finding printed twice. The id heuristic skips titled lines; their identity
  is the parsed `file:line`.
- **D6 — Hook 6 → 7**, schema stays 4, plugin version unchanged (as in specs
  002 and 003).

## Files

```text
assets/pre-push.sample            # D1-D5, marker 7
scripts/verify-parser.py          # + codex-titled fixture checks
scripts/verify-prompt-delivery.py # NEW: whole hook vs stand-in codex binaries
tests/fixtures/codex-titled.txt   # NEW: recorded raw review, paths neutralised
.github/workflows/wingman-ci.yml  # marker 7, runs the new verifier
README.md, skills/review-loop/SKILL.md, docs/wingman-v3-features.md
```

## Testing

- `verify-prompt-delivery.py` runs the whole hook in the foreground in a
  scratch repo with stand-in `codex` and `gh` first on PATH. Each stand-in
  records its argv and stdin, so the check is on what codex was handed.
  Cases: current codex, current codex with `WINGMAN_MODEL`, a codex that
  rejects a prompt, a codex that fails with 401.
- `verify-parser.py` gains the recorded fixture plus P0/en-dash, diff-marker
  and legacy-fixture checks.
- Manual: a live run with codex 0.172.0 (SC-001) and a re-parse of the three
  recorded artifacts (SC-002).
