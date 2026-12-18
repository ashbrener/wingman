# Wingman

**A second pair of eyes from a model that didn't write your code.** When you
push a branch with an open PR, a different AI (codex, gemini, or claude) reviews
your diff and hands you a findings table to act on — nothing blocks the push. A
round cap (one review per PR by default) keeps it from grinding into trivia. Fixes you accept get written
back into your project's rules and linter config, so the same issue never comes
back.

Cross-model review + a learning loop + convergence tracking, in one pre-push hook.

## Why cross-model?

The model that writes your code has blind spots — it follows its own patterns and won't catch its own mistakes. A different model reviews from first principles, catching things the first model would never flag on itself.

For example: if Claude Opus writes your code, use Codex (GPT) as the reviewer. If Gemini writes your code, use Claude as the reviewer. The point is **the reviewer is a different model than the writer** — that's where the value comes from.

Wingman ships with [Codex](https://github.com/openai/codex) as the default reviewer. `/review-setup` will install it for you if it's not already present.

## Install

**As a Claude Code plugin (recommended):**

```bash
/plugin marketplace add ashbrener/wingman
/plugin install wingman
/wingman:review-setup
```

**As skills for any agent (45+ supported):**

```bash
npx skills add ashbrener/wingman
/review-setup
```

Either way you get three review capabilities:

| Skill | Plugin command | Skills-CLI command | Purpose |
|---|---|---|---|
| `review-setup` | `/wingman:review-setup` | `/review-setup` | Install git hook, `.reviews/` dir, and patterns rule file |
| `review-loop` | `/wingman:review-loop` | `/review-loop` | Review → categorize → fix → encode learned patterns |
| `review-retro` | `/wingman:review-retro` | `/review-retro` | Weekly retrospective — trends, pruning, automation recs |

## Quick start

```bash
# 1. Install skills (supports 45+ AI coding agents)
npx skills add ashbrener/wingman                # all agents
npx skills add ashbrener/wingman -a <agent>     # specific agent only

# 2. Run setup — installs git hook, .reviews/, rules file
#    Checks for reviewer CLI and installs if missing
/review-setup

# 3. Work on your feature branch, commit, push
#    Cross-model review runs in background after push — you keep working
#    The agent auto-surfaces the findings table in chat ~60-120s later;
#    no need to invoke /review-loop manually.

# 4. If the agent misses the auto-surface (or you want to re-open findings):
/review-loop

# 5. Weekly, run a retrospective
/review-retro
```

`/review-setup` is idempotent — safe to run multiple times. It detects your hooks directory (`.git-hooks/`, `.githooks/`, `.husky/`, or `.git/hooks/`) and appends to existing pre-push hooks rather than overwriting.

### Upgrades

Wingman has **two things that version independently**:

- **The plugin / skills** (Claude Code) — updated via `/plugin update wingman` when the plugin `version` is bumped. Community-marketplace installs pick this up automatically: the catalog re-pins on each release and syncs nightly.
- **The `pre-push` hook** (installed in each repo) — updated by re-running setup. **Updating the plugin does _not_ touch an already-installed hook** — re-run `/wingman:review-setup` in the repo to upgrade it. (The `review-loop` skill also warns you when your hook is behind.)

The Wingman block in your `pre-push` hook carries a `# wingman-hook-version: N` stamp (currently `8`). Re-running the installer — `/wingman:review-setup`, `bash scripts/install.sh`, or `npx skills add ashbrener/wingman` — compares the installed version against the version shipped in the pack:

- **older installed** → strips the old block and appends the new one (in-place upgrade)
- **same version** → skips, leaves the hook untouched
- **`--force` / `--reinstall`** → unconditionally replaces the block (use this when you want to force a re-stamp without bumping the version, e.g. recovering from a hand-edited hook)

This means bug fixes to the hook propagate the next time you re-run setup. Any older install — no stamp (treated as v1), or v2 through v7 — is upgraded to v8 in place, leaving exactly one Wingman block and preserving your `.reviews/` data and your own hook lines before and after the block.

Before rewriting or removing a hook, the installer saves a copy as `.git/wingman-backups/<hook>.bak-<timestamp>`. Backups go under `.git/`, not beside the hook, because a hooks directory such as `.husky`, `.githooks` or a `core.hooksPath` folder may be committed. It finds the old block by its start and end markers, matched without regard to case. If the start marker has no end marker, the installer refuses with a message and changes nothing, rather than guessing where the block ends. (Up to v7 the installer matched the end marker case-sensitively. A hook whose block ended in `# --- end Wingman ---` had no match, so everything from the block to the end of the file was deleted, including the user's own lines after it.)

#### What's new in v8

A review-round cap. Up to v7 the hook reviewed every push to a non-main branch, so a PR collected round after round, and the late rounds were trivia. `WINGMAN_MODE` was documented, but the hook never read it. In v8 a push is reviewed only when all of these hold, checked in this order:

1. `WINGMAN_MODE` is not `off`.
2. Fewer than `WINGMAN_MAX_ROUNDS` counted rounds are recorded for this branch in `.reviews/_convergence.json`. Failed and missing runs don't count (v6). Every review still running in the background counts too: each one has its own marker, `.reviews/_inflight-*.json`, so quick pushes can't slip under the cap while earlier reviews are still running.
3. The diff against the base (`git diff <base>...HEAD`, computed only once checks 1 and 2 pass) differs from the last counted round's diff and from the diff of a review still running. A rebase or an empty commit that leaves the diff the same gets no new review.
4. The branch has an open PR that isn't a draft. This is checked in the background with `gh`, so the push is never delayed. If `gh` is missing, not logged in, offline, or the remote isn't on GitHub, the hook can't tell, so the review runs. The cap and the diff check still limit it.

The first push of a new branch is usually made before its PR exists, so it is never reviewed, and it uses up no round. The first review comes on the first push after the PR is opened (or marked ready). To get a review without a PR, push with `WINGMAN_FORCE=1`.

When a push is skipped, the hook prints one line saying why, such as `Wingman: review skipped, round cap reached (1 of 1 on this branch, advisory mode; raise WINGMAN_MAX_ROUNDS for more).` A warning about a bad setting is added to that same line. Nothing is written to `.reviews/`.

| Setting | Behaviour |
|---|---|
| `WINGMAN_MODE=off` | Never reviews. `WINGMAN_FORCE` doesn't override it. |
| `WINGMAN_MODE=advisory` *(default)* | Caps at 1 round per branch, unless `WINGMAN_MAX_ROUNDS` sets another number. |
| `WINGMAN_MODE=strict` | Caps at 2 rounds per branch, unless `WINGMAN_MAX_ROUNDS` sets another number. |
| `WINGMAN_MAX_ROUNDS=N` | Sets the cap: this env var, then a `.wingman-max-rounds` repo file, then the mode's default. `0` means never review. |
| `WINGMAN_FORCE=1` | Reviews even with no open PR, a draft PR, or an unchanged diff. It **never** passes the cap. |

The round that reaches the cap carries a `[ROUND CAP]` notice, so whoever reads it knows no further review will follow. Each artifact records the cap it ran under (`convergence.mode`, `convergence.max_rounds`). Each ledger round records its `diff_sha`. The ledger also no longer forgets a branch when you push another one. Before v8, switching branches reset the counts. Now the other branch's rounds are kept under `other_branches` and restored when you come back.

The background review now turns off `set -e` and `pipefail` for itself. If a parent hook set them, the first `grep` that matched nothing used to kill the review without writing an artifact.

See [`specs/005-review-round-cap`](specs/005-review-round-cap/).

#### What's new in v7

Codex now actually receives Wingman's prompt. Up to v6 the hook ran `codex review --base <base> --prompt-file <file>`, but codex has no `--prompt-file` option. That call failed, and the fallback ran `codex review --base <base>` with no prompt at all. Your `.wingman-exemptions.yaml` entries and the related-path audit never reached codex, yet the artifact still listed the exemption ids under `exemptions` as if they had.

codex takes review instructions as a prompt (`-` reads it from stdin) but refuses `--base` together with a prompt. So v7 names the base branch inside the prompt and pipes the prompt to `codex review -`. If an older codex rejects the prompt with a usage error, the hook falls back to a plain `--base` review and says so:

- `review_outcome.prompt_delivered` is `true` when the reviewer got the prompt and `false` when it fell back (`prompt_error` holds codex's error line).
- On a fallback, `exemptions` is empty and the ids move to `exemptions_not_delivered`, with a `[PROMPT NOT DELIVERED]` notice. The artifact never claims an exemption was applied when it wasn't.

v7 also parses codex's current finding format. codex 0.17x writes each finding as `- [P1] Title — /abs/path/file.py:12-14` followed by an indented body. Neither parser shape matched it, so `parsed_findings` stayed empty. Those findings now parse: the absolute path is made repo-relative, the line range is kept (`line`, `end_line`), and the body and title are captured (`category` is `null`, since codex doesn't give one; `[P0]` counts as P1). codex prints its final message twice, so duplicate findings are dropped, and the legacy `[P1]` grep counts distinct lines. Before, every finding counted twice, which pushed P2 counts past the stop-rule's limit of two.

See [`specs/004-codex-prompt-and-titled-findings`](specs/004-codex-prompt-and-titled-findings/).

#### What's new in v6

A review that did not run is no longer counted as a round. Before v6, a missing reviewer CLI or a reviewer that exited with an error — for example codex returning HTTP 401 because it isn't logged in — was recorded in `.reviews/_convergence.json` as a round with zero findings. That looks exactly like a clean round, so two such pushes met the stop-rule and printed a `[CONVERGENCE NOTICE]` on a branch nobody had reviewed.

Now each push records whether its review actually ran, in a `review_outcome` object (`succeeded`, `failed` or `missing`, plus the reason and the reviewer's exit status):

- **Only a succeeded review is a round.** Failed and missing runs go into the ledger's `uncounted_runs` list instead of `rounds`. They don't count toward the stop-rule, and they don't reset or advance the clean-round streak. A run that fails between two clean rounds leaves those two rounds consecutive.
- **The artifact is still written.** It has `status: "review_failed"` or `"reviewer_missing"`, keeps the reviewer's output in `raw_review` so you can see the error, and adds a `[REVIEW FAILED]` or `[REVIEWER MISSING]` notice.

The failure rule is the same for every reviewer (codex, gemini and claude). The first condition that matches decides:

1. The reviewer CLI isn't on your PATH, or `WINGMAN_REVIEWER` names an unknown reviewer: `missing`.
2. The reviewer exited with a non-zero status: `failed`.
3. The reviewer produced no output: `failed`.
4. One of the last 5 non-empty lines of output starts with an error signature for that reviewer, and the review reported no findings: `failed`. Examples are codex's `ERROR: unexpected status 401 Unauthorized`, claude's `Invalid API key · Please run /login`, and gemini's `Please set an Auth method`.

Anything else counts as `succeeded`. When the rule is unsure it marks the run as failed, because an uncounted run only delays convergence by one push, while a false round can fake convergence.

v6 also fixes red CI being recorded as "no CI". `gh pr checks` prints valid JSON but exits with status 1 when a check fails, and 8 when one is pending. The hook treated that exit status as an error and replaced the JSON with an empty list. The review then recorded CI as `NONE`, left out the synthetic red-CI P1, and could report convergence while CI was failing. The hook now captures the output and the exit status separately and uses the JSON whenever it parses. It falls back to `UNKNOWN` only when there's no usable output.

See [`specs/003-failed-review-not-a-round`](specs/003-failed-review-not-a-round/).

#### What's new in v5

The hook now parses findings when it writes the review file, instead of leaving `.reviews/*.json` with no machine-readable list. A new `parsed_findings` array holds what the reviewer reported (file, line, category, severity, priority and description), and the P1/P2/P3 counts come from that list. Before v5, codex's own output format counted as zero findings, so the stop-rule could fire on round one while real findings went unread. `findings` stays empty until `/review-loop` categorizes them. The artifact schema is now `"4"`, and `python3 scripts/migrate-reviews.py` backfills older files. See [`specs/002-emit-time-finding-parse`](specs/002-emit-time-finding-parse/).

#### What's new in v4

Pluggable reviewer — `WINGMAN_REVIEWER` selects who reviews: `codex` (default), `gemini`, or `claude`. The codex path is unchanged; gemini/claude get a constructed diff plus a uniform `[P1/P2/P3]` prompt so the rest of the loop is reviewer-neutral. A missing or unknown reviewer writes a `reviewer_missing` record instead of blocking the push, and choosing `claude` in a Claude-authored repo adds a non-blocking cross-model note. See the `WINGMAN_REVIEWER` row under [Configuration](#configuration).

#### What's new in v3

Four upgrades, all driven by lessons from a 12-round wingman convergence on `project-arc` spec 004 — see [`docs/wingman-v3-features.md`](docs/wingman-v3-features.md) for the full write-up.

| # | Feature | Effect |
|---|---|---|
| 1 | `.wingman-exemptions.yaml` | Codex skips findings ratified out-of-scope by the project (e.g. constitutional rules, ratified ADRs). The installer ships a sample at `.wingman-exemptions.yaml.sample`. |
| 2 | CI status awareness | After the review, the hook calls `gh pr checks` and prepends a synthetic P1 finding if a required check is RED — so the next remediation round addresses CI red instead of bandaging local-green code. |
| 3 | Round tracking + convergence detection | `.reviews/_convergence.json` ledger; emits `[CONVERGENCE NOTICE]` when the stop-rule fires (`0 P1 + ≤2 P2` for 2 consecutive rounds) and `[STAGNATION ALERT]` when the same finding ID flags twice in a row. |
| 4 | Audit-related-paths prompt | Codex now audits code paths importing from / imported by the changed modules — bigger per-round prompts → fewer total rounds. |

Run `bash scripts/install.sh --help` for full installer usage details.

## Configuration

The pre-push hook honors these optional environment variables. All have sensible defaults.

| Var | Default | Effect |
|---|---|---|
| `WINGMAN_MODE` | `advisory` | Review INTENSITY, staged by project maturity: `off` (early — pre-users, iterating: the hook never reviews), `advisory` (maturing — one round per PR, fix what's cheap, record the rest), `strict` (mature — artifacts that propagate to other repos, destructive paths, security surfaces: up to 2 rounds per PR). Resolution: this env var → a `.wingman-mode` repo file → `advisory`. **No mode blocks a merge or a push** — what blocks is your own lint/typecheck/test gate. |
| `WINGMAN_MAX_ROUNDS` | `1` (advisory), `2` (strict) | Counted review rounds per branch before Wingman stops reviewing it. Failed runs don't count. `0` means never review. Resolution: this env var → a `.wingman-max-rounds` repo file → the mode's default. |
| `WINGMAN_FORCE` | _(unset)_ | `1` reviews even with no open PR, a draft PR, or a diff unchanged since the last round. It never passes the round cap and never overrides `WINGMAN_MODE=off`. |
| `WINGMAN_REVIEWER` | `codex` | Which reviewer CLI runs: `codex`, `gemini`, or `claude`. Pick a **different model than the one that wrote the code** — that's where cross-model value comes from. Resolution: this env var → a `.wingman-reviewer` repo file → `codex`. A missing/unknown reviewer CLI writes a `reviewer_missing` record instead of blocking the push, and that push never counts as a convergence round. (Choosing `claude` in a Claude-authored repo still runs, with a note suggesting a different model.) |
| `WINGMAN_BASE` | `main` | Git base used for the review diff. Set to a feature-branch fix-commit SHA to review only the round-N delta — much faster than re-reviewing the whole branch each round. |
| `WINGMAN_MODEL` | _(unset)_ — the reviewer CLI's own latest | Pin a specific model for the selected reviewer (e.g. `gpt-5.5`). Leave unset for always-latest behavior; each reviewer CLI picks whichever model it supports. |

Examples:

```bash
# Faster iteration during a review-fix loop: review only the latest commit
WINGMAN_BASE=$(git rev-parse HEAD~1) git push

# Cost-tier control: pin to a smaller model
WINGMAN_MODEL=gpt-5.4 git push
```

### Pre-push sync reviews

The hook is always async — push proceeds immediately. When you want a sync review on a material change (the agent workflow), run codex manually before push:

```bash
codex review --base HEAD~1     # block ~60-90s; findings stream to terminal
# fix findings, repeat until clean
git push                       # hook fires async behind you (redundant but harmless)
```

This keeps the hook simple and lets sync vs async be an act-by-act choice rather than a global config knob.

## Output schema (`wingman_schema_version: "4"`)

`.reviews/<timestamp>-<branch>.json` looks like:

```jsonc
{
  "wingman_schema_version": "4",
  "branch": "feature-x",
  "timestamp": "2026-04-27-104051",
  "base": "main",
  "reviewer": {
    "tool": "codex",
    "tool_version": "0.121.0",
    "model": "gpt-5.5",
    "provider": "openai",
    "reasoning_effort": "medium",
    "session_id": "019dce11-...",
    "wall_seconds": 87
  },
  "review_outcome": {                       // hook v6 — did the reviewer actually run?
    "state": "succeeded",                   // succeeded | failed | missing
    "reason": null,                         // e.g. "reviewer exited with status 1"
    "exit_status": 0,
    "counted": true,                        // only succeeded runs are convergence rounds
    "prompt_delivered": true,               // hook v7 — did the reviewer get the Wingman prompt?
    "prompt_error": null                    // codex's usage error when it did not
  },
  "ci_status": {                            // v3 — gh pr checks snapshot
    "state": "FAILURE",
    "checks": [/* …gh pr checks output… */],
    "pr_number": "42",
    "failing": [{ "name": "quality-gate", "state": "FAILURE", "link": "…" }]
  },
  "convergence": {                          // v3 — round summary
    "round": 8,                             // null when the run was not counted
    "counted": true,
    "p1_count": 0,
    "p2_count": 2,
    "p3_count": 0,
    "stop_rule_met": true,
    "consecutive_zero_p1_rounds": 5,
    "stagnation_ids": [],
    "trend": "converging",
    "mode": "strict",                       // hook v8 — the cap this push ran under
    "max_rounds": 8
  },
  "exemptions": ["shim-files-flat-paths"],   // v3 — IDs from .wingman-exemptions.yaml, sent to the reviewer
  "exemptions_not_delivered": [],            // v7 — IDs the reviewer never saw (prompt not delivered)
  "synthetic_findings": ["[P1] CI status: …"],
  "notices": ["[CONVERGENCE NOTICE] …"],
  "raw_review": "...full codex output...",
  "parsed_findings": [/* hook v5 — what the reviewer reported, parsed at emit time */],
  "findings": [],
  "resolutions": [],
  "status": "needs_categorization"         // or clean | review_failed | reviewer_missing
}
```

The structured `reviewer` block makes it trivial to compare findings across models, plot review-time trends, and audit which model produced which output. v3 adds `ci_status`, `convergence`, `exemptions`, `synthetic_findings`, and `notices` — see [`docs/wingman-v3-features.md`](docs/wingman-v3-features.md). Older v1/v2 files (no `wingman_schema_version` or `"2"`) can be upgraded in place with `python3 scripts/migrate-reviews.py` from this repo.

## How it works

```
commit (x many)
  → pre-commit: linter (ruff/eslint) + fast checks [blocking]

push
  → pre-push: tests [blocking] + cross-model review [background, non-blocking]
  → push proceeds, you keep working
                                    ↓
                        findings saved to .reviews/
                                    ↓
        agent auto-surfaces the findings table in chat after push
        (no need to type /review-loop manually — it's ambient)
                                    ↓
              user chooses: all | agreed | one | defer | per-row | none
                     ↓
          "all"     → background agent fixes everything
          "agreed"  → background agent fixes only agent-approved findings
          "one"     → walk through 1-by-1 with diff preview (y/n/all/stop)
          "defer"   → record rationale + encode as known false positive
          "per-row" → e.g. `01:fix 02:defer 03:fix`
          "none"    → skip fixes, encode patterns only
                     ↓
              lint findings                   non-lint findings
                     ↓                              ↓
          add linter rule                  fix in code + encode
          (ruff, eslint, etc.)             in .claude/rules/review-patterns.md
                     ↓                              ↓
              auto-fix applied             pattern learned — won't recur
```

### The review table

A different model reviews your code. Your agent gives a second opinion. You make the call.

| # | Severity | Category | File | Opinion |
|---|---|---|---|---|
| 1/16 | 🔴 CRITICAL | security | `hello_world.py:114` | Agree — eval() is never safe |
| 2/16 | 🟠 HIGH | security | `hello_world.py:22` | Agree — classic SQL injection |
| 3/16 | 🟡 MEDIUM | logic | `hello_world.py:27` | Agree — null check needed |
| ... | ... | ... | ... | ... |

> **all** fix everything · **agreed** fix agent-approved · **one** walk through · **defer** record rationale · **per-row** e.g. `01:fix 02:defer` · **none** done

### The 1-by-1 walk-through

Each finding shows a diff preview. You respond `y`, `n`, `all`, or `stop`.

| # | Severity | Category | File | Opinion |
|---|---|---|---|---|
| 1/16 | 🔴 CRITICAL | security | `hello_world.py:114` | Agree |

```diff
- result = eval(user_input)
+ try:
+     result = int(user_input)
+ except ValueError:
+     print("Invalid input"); sys.exit(1)
```

> **y** fix · **n** skip · **all** fix remaining · **stop** done

## How it improves over time

```
Week 1:  Reviewer flags ~15 issues per review
         → 8 become linter rules, 5 become learned patterns

Week 2:  Reviewer flags ~7 issues
         → Agent already avoids the encoded patterns

Week 4:  Reviewer flags 2-3 issues
         → Mostly novel edge cases

Week 8:  Reviews are near-empty
         → /review-retro confirms — consider spot-checks only
```

## What gets created in your project

```
your-project/
├── .claude/rules/review-patterns.md   # Learned patterns (auto-loaded by agent)
├── .reviews/                          # Review data (gitignored)
│   ├── 2026-04-15-120000-feature-auth.json
│   ├── _convergence.json              # v3 — round-tracking ledger (gitignored)
│   └── ...
├── .wingman-exemptions.yaml.sample    # v3 — copy to .wingman-exemptions.yaml to activate
└── .git-hooks/pre-push                # Wingman block appended (or wherever your hooks live)
```

## Stack-agnostic

Wingman detects your project's linter automatically:
- Python → ruff
- JavaScript/TypeScript → eslint or biome
- Go, Rust, etc. → language-appropriate tooling

## CI

Every pull request runs [`.github/workflows/wingman-ci.yml`](.github/workflows/wingman-ci.yml), which exercises three jobs:

| Job | What it does |
|---|---|
| `lint` | `shellcheck --severity=error` on `scripts/install.sh` and `assets/pre-push.sample` |
| `syntax` | `bash -n` on both shell files; extracts the embedded Python heredoc from the hook and runs `py_compile` on it; runs `scripts/verify-parser.py` (finding parser against recorded fixtures) `scripts/verify-convergence.py` (failed or missing reviews never count as convergence rounds) `scripts/verify-prompt-delivery.py` (runs the whole hook against stand-in `codex` binaries and checks what codex was actually handed) and `scripts/verify-round-cap.py` (runs the whole hook under `bash -u` and `set -euo pipefail` against stand-in `codex` and `gh`, checking the round cap, the modes, `WINGMAN_FORCE`, the PR and draft checks, the unchanged-diff check and per-branch counts) |
| `install-smoke` | Runs the installer through its scenarios — fresh install, v1/v2/v3 → v8 upgrades, a block whose end marker is lowercase (your lines after it survive, and a backup is written), a block with no end marker (refused, file untouched), `--force` reinstall, exemption-file parsing, and `_convergence.json` ledger schema validation — asserting the hook ends up with exactly one Wingman block and the correct `# wingman-hook-version` stamp |

CI runs on Linux. The installer itself is portable to macOS — PR #6 switched to a cross-platform `mktemp` invocation that works on both BSD (macOS) and GNU (Linux) coreutils, so the same `bash scripts/install.sh` flow is exercised in development on macOS and in CI on Linux.

## License

MIT
