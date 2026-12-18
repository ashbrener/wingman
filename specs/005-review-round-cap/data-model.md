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

## `_inflight-<branch>.json` (new, transient)

`{"pid": <background job pid>, "diff_sha": "<fingerprint>"}`. Written when a
review starts and removed when it ends. Ignored when the pid is not alive.
