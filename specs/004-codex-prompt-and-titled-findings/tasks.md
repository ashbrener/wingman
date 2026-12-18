# Tasks: Codex gets the prompt, and its findings parse

- [X] T001 Confirm codex-cli 0.172.0 behaviour: no `--prompt-file`; `--base`
  refuses a prompt; `codex review -` reads the prompt from stdin and honours an
  exemption (live, throwaway repo).
- [X] T002 Add `tests/fixtures/codex-titled.txt` from a recorded raw review,
  home and repo paths replaced with `/home/dev/project`, session id zeroed.
- [X] T003 `verify-parser.py`: titled fixture (6 findings, P1 + 5 x P2,
  relative path, range, title, body, counts (1, 5, 0)), P0/en dash, diff
  markers, legacy fixture now parsed.
- [X] T004 Parser block: `_TITLED_LINE`, `_relative`, dedupe,
  `_parse_findings(text, root)`; `_count_pri` counts distinct lines.
- [X] T005 Writer: parse with the repo root; skip titled lines in the id
  heuristic.
- [X] T006 `scripts/verify-prompt-delivery.py` (four stand-in codex cases).
- [X] T007 Hook: prompt on stdin, base named in the prompt, usage-error-only
  fallback; pass delivery to the writer.
- [X] T008 Writer: `prompt_delivered`, `prompt_error`,
  `exemptions_not_delivered`, `[PROMPT NOT DELIVERED]` notice.
- [X] T009 Marker 6 → 7; history entry; CI asserts 7 and runs the new
  verifier.
- [X] T010 README (current version 7, What's new in v7, schema example, CI
  table), `skills/review-loop/SKILL.md`, `docs/wingman-v3-features.md`.
- [X] T011 Live run with the fixed hook and codex 0.172.0 (SC-001); re-parse
  the three recorded artifacts (SC-002).
