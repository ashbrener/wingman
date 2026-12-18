# Data model — hook v7 (schema 4, additive)

## Review artifact

| Field | Change |
|---|---|
| `review_outcome.prompt_delivered` | NEW. `true`: the reviewer received the Wingman prompt. `false`: it fell back to a prompt-less review. `null`: no reviewer ran, or an older caller. |
| `review_outcome.prompt_error` | NEW. codex's usage error line when the prompt was not delivered, else `null`. |
| `exemptions` | Now only the ids actually sent to the reviewer. |
| `exemptions_not_delivered` | NEW. Ids from `.wingman-exemptions.yaml` the reviewer never saw. `[]` when the prompt was delivered. |

## Parsed finding, titled shape (new)

Source line: `[- ][P0-3] <title> — <path>[:<line>[-<end>]]`, then indented body lines.

| Field | Value |
|---|---|
| `file` | repo-relative when the path is under the repo root, else as written |
| `line` / `end_line` | integers, or `null` |
| `category` | `null` (codex gives none) |
| `severity` | P0 `critical`, P1 `high`, P2 `medium`, P3 `low` |
| `priority` | P0 and P1 → `P1`; P2 → `P2`; P3 → `P3` |
| `title` / `description` | the title (description mirrors it, as the one-line summary) |
| `body` | indented lines joined by spaces, or `null` |

Findings in the spec 002 pipe shape are unchanged.
