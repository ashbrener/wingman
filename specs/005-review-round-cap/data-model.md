# Data model — hook v8 (schema 4, additive)

## Review artifact

| Field | Change |
|---|---|
| `convergence.mode` | NEW. `off` / `advisory` / `strict` as applied, or `null` from an older caller. |
| `convergence.max_rounds` | NEW. The cap this push ran under, or `null`. |
| `notices` | May hold `[ROUND CAP] Round N of N ...` on the last round the cap allows. |

## `_convergence.json`

| Field | Change |
|---|---|
| `rounds[].diff_sha` | NEW. `git hash-object` of `git diff <base>...HEAD`, or `null`. |
| `other_branches` | NEW. `{branch: {rounds, convergence, uncounted_runs}}` for branches pushed earlier. The top level is still the current branch's ledger. |

## `_inflight-<branch>-<ts>-<pid>-<random>.json` (new, transient, one per running review)

`{"branch": "<branch>", "pid": <review's pid, or null until claimed>,
"diff_sha": "<fingerprint>", "created": <epoch seconds>}`. Written by the
hook before the review starts, claimed by the review with its pid, removed by
that review when it ends. Live when the pid is alive, or when unclaimed and
under a minute old. Dead markers are deleted by the next push.
