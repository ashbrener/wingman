---
name: review-loop
description: Run cross-model review, categorize findings, fix issues, and encode learned patterns into project rules
---

# Wingman: Review Loop

Run the full review feedback loop: review code with the configured reviewer
(`WINGMAN_REVIEWER`, default `codex`), present findings for user decision, fix
issues, and encode learned patterns so they don't recur.

## Protocol: auto-surface after push

(Skipped entirely when `WINGMAN_MODE=off` — see Posture below.)

Whenever the agent runs `git push` in a repo that has Wingman installed
(detectable by the presence of the `# --- Wingman: Codex review` marker
in the repo's `pre-push` hook), the review runs in the background and
finishes ~60-120 seconds later. The agent MUST:

1. Return control to the user immediately after `git push` completes
   (the hook is non-blocking — don't wait for the review). If the push
   output has a `Wingman: review skipped, ...` line (hook v8+: mode off,
   round cap reached, or diff unchanged), no review is coming: relay that
   line once and stop here.
2. Tell the user: *"Pushed. Wingman review running in the background;
   I'll surface the findings table here when it's ready."*
3. Schedule a follow-up check (e.g. `ScheduleWakeup(delaySeconds: 120)`)
   that re-enters this skill.
4. On wake-up, scan `.reviews/*.json` for the latest file whose `status`
   is `needs_categorization`; if present, proceed to Step 1 below and
   render the findings table inline in chat, unprompted. If no new
   artifact appeared, the hook skipped the review in the background (no
   open PR, or a draft PR; it prints one `Wingman:` line saying so). Say so
   once, and don't keep checking.

This makes the review an ambient part of the push flow, not a manual
step the developer has to remember.

## Posture: advisory, and staged by project maturity

**Wingman review NEVER blocks a merge and NEVER blocks a push.** Findings are
information for the author. What blocks is the project's own verification gate
(lint / typecheck / tests) — fast, deterministic, and about things that actually
break. A review that is still running, or that found something, is not a reason
to hold a merge.

Review INTENSITY is set by `WINGMAN_MODE` (env var → a `.wingman-mode` repo file
→ default `advisory`), because an exhaustive loop kills traction on young code:

| Mode | When | Behavior |
|---|---|---|
| `off` | Early — pre-users, iterating fast | The hook never reviews. Say so once per session; never nag. |
| `advisory` *(default)* | Maturing — real consumers, shipping | ONE round per PR (the hook's cap). Surface findings, fix what's cheap and obviously right, record the rest, move on. |
| `strict` | Mature — artifacts that propagate to other repos, destructive paths, security surfaces | Up to 2 rounds per PR (the hook's cap). Still advisory: the author decides when to stop. |

Since hook v8 the hook enforces this itself. `WINGMAN_MAX_ROUNDS` (env var → a
`.wingman-max-rounds` repo file → the mode's default) overrides the number of
rounds; failed runs never count. The hook also skips draft PRs, branches with no
open PR (when `gh` can tell), and a diff unchanged since the last round.
`WINGMAN_FORCE=1` passes those three checks but never the cap. An artifact whose
notices include `[ROUND CAP]` is the last review this branch gets: never tell
the user to push again for another round. Raising the cap is their call.

Whatever the mode, look harder at findings in **destructive paths** (delete /
overwrite / migrate), **artifacts this repo stamps into other repos** (a defect
there propagates and needs a re-stamp to retract), and **credentials or `.env`
handling**. Those are worth a follow-up before shipping even when everything
else is deferred.

Findings you don't fix are **recorded, not owed**: write them to the project's
review-patterns file with a one-line rationale and land follow-ups in follow-up
PRs. A deferral is an audit trail, not debt blocking the merge.

## Hook version check (drift detection)

<!-- CURRENT_HOOK_VERSION: keep in sync with the wingman-hook-version stamp in assets/pre-push.sample -->

The current Wingman hook version is **8** (artifact schema 4). Before gathering findings, read the
installed `pre-push` hook (the file containing the `# --- Wingman: Codex review`
marker — check `git config core.hooksPath`, then `.git-hooks/`, `.githooks/`,
`.husky/`, `.git/hooks/`) and find its `# wingman-hook-version: N` stamp.

If `N` is missing or **less than 8**, surface a one-line, non-blocking notice
before continuing:

> ⚠️ Your Wingman hook is v`N` (latest is v8). Run `/wingman:review-setup` to
> upgrade — it's in-place, keeps exactly one hook block, and preserves your
> `.reviews/` data.

Then proceed normally — never block the review on a stale hook. (Updating the
Wingman plugin does not update the git hook; this is the reminder to re-run
setup.)

## Step 1: Gather findings

**Read `parsed_findings`, not `findings`.** `findings` is YOUR output — it is
empty on every freshly emitted artifact, so an empty `findings` never means the
review was clean. `parsed_findings` (schema 4+) is what the reviewer actually
reported. On a pre-v4 artifact `parsed_findings` is absent or empty by
construction: fall back to reading `raw_review` directly. The same applies to
`convergence.p1_count` — before schema 4 those counts could read zero while
findings existed, so never declare convergence from an old artifact's counts.

**A review that did not run is not a review.** An artifact with
`status: "review_failed"` or `"reviewer_missing"` (hook v6+, see
`review_outcome`) records a reviewer that was not installed or exited with an
error — for example a codex 401 because it is not logged in. Its empty findings
mean *nothing was reviewed*, never *clean*. Don't categorize it; tell the user
once what failed (the reason is in `review_outcome.reason`, the output in
`raw_review`) and how to fix it (`codex login`, install the CLI). Such runs are
logged in `_convergence.json` under `uncounted_runs` and never count toward the
stop-rule.

**A review without the prompt ran without the exemptions.** When
`review_outcome.prompt_delivered` is `false` (hook v7+), the reviewer CLI
rejected Wingman's prompt and reviewed with its defaults; the ids it never saw
are in `exemptions_not_delivered`. Findings that match those exemptions are
expected noise, not new work: say once that the reviewer CLI needs upgrading.


Check `.reviews/` for files with `"status": "needs_categorization"`.

If uncategorized findings exist, use those. If none exist (or `.reviews/` is empty), run a fresh review:
- Run the configured reviewer (`WINGMAN_REVIEWER`, default `codex`) to review the diff between the current branch and `main`. For codex, use `/codex:rescue` or `codex review`; for gemini/claude the pre-push hook constructs the prompt automatically (or invoke the CLI directly with the same instructions).
- Ask the reviewer to report, per finding: line number, category (lint/logic/architecture/security), severity (critical/high/medium/low), and a one-line description.
- Save the output to `.reviews/<timestamp>-<branch>.json` in the standard format

### Review file shape (`wingman_schema_version: "2"`)

```jsonc
{
  "wingman_schema_version": "2",
  "branch": "feature-x",
  "timestamp": "2026-04-27-104051",
  "base": "main",                 // git base used for the diff (WINGMAN_BASE)
  "reviewer": {
    "tool": "codex",              // reflects WINGMAN_REVIEWER (codex|gemini|claude)
    "tool_version": "0.121.0",    // reviewer CLI version
    "model": "gpt-5.5",           // model that did the review
    "provider": "openai",
    "reasoning_effort": "medium",
    "session_id": "019dce11-...",
    "wall_seconds": 87            // time codex spent generating the review
  },
  "raw_review": "...full codex output, kept for forensics...",
  "parsed_findings": [            // machine-parsed AT EMIT TIME (schema 4+)
    {"file": "src/x.py", "line": 23, "category": "logic",
     "severity": "high", "priority": "P1", "description": "..."}
  ],
  "findings": [],                 // populated by /review-loop categorization
  "resolutions": [],              // populated when fixes land
  "status": "needs_categorization"
}
```

Older files written by wingman v1 (no `wingman_schema_version` field) are
upgraded by `python3 scripts/migrate-reviews.py` from the wingman repo.
Consumer code should branch on the presence of `wingman_schema_version`
to handle both shapes.

## Step 2: Parse, categorize, and present overview

For each uncategorized review file, parse the `raw_review` field and extract individual findings. Categorize each as:

| Category | Description |
|---|---|
| **lint** | Code style, formatting, naming |
| **logic** | Correctness, edge cases, bugs |
| **architecture** | Structure, coupling, abstractions |
| **security** | Vulnerabilities, injection, auth |

For EACH finding, Claude must also provide its own independent assessment in a "Claude" column:
- **Agree** — Claude concurs with the finding and severity
- **Agree, bump severity** — Claude agrees but thinks severity should be higher/lower (explain why)
- **Disagree** — Claude thinks this is a false positive or not worth fixing (explain why)
- **Skip** — Not applicable in this context (e.g., test file, intentional pattern)

**Present the full overview table sorted by file path (alphabetical) then line number.**

Table formatting rules:
- Use zero-padded finding numbers: `01/16`, `02/16`, etc.
- Severity uses colored emoji: 🔴 CRITICAL, 🟠 HIGH, 🟡 MEDIUM, 🔵 LOW
- Pad header cells with centered text between bullets: `· Header ·`
- File and Claude columns must be wide — pad headers with spaces to set minimum column width
- Keep Claude opinions concise but informative (~40-50 chars)

Example:

```markdown
| · # · | · Severity ·   | · Category · | ·                    File                    · | ·                              Claude                              · |
|-------|----------------|--------------|------------------------------------------------|--------------------------------------------------------------------|
| 01/16 | 🔴 CRITICAL    | security     | `hello_world.py:114`                           | Agree — eval() is never safe on user input                         |
| 02/16 | 🟠 HIGH        | security     | `hello_world.py:22`                            | Agree — classic SQL injection                                      |
| 03/16 | 🟠 HIGH        | security     | `hello_world.py:60`                            | Agree — same pattern as #2                                         |
| ...   | ...            | ...          | ...                                            | ...                                                                |
| 14/16 | 🟡 MEDIUM      | architecture | `hello_world.py:34`                            | Disagree — test file, refactoring adds no value                    |
| 15/16 | 🔵 LOW         | lint         | `hello_world.py:81`                            | Agree — ruff already catches this with F841                        |
```

After the table, show the action bar:

> **all** fix everything · **agreed** fix only where Claude agrees · **one** walk through 1-by-1 · **defer** mark non-actionable with rationale · **per-row** e.g. `01:fix 02:defer 03:fix` · **none** done

### Per-row response format

Users may reply with a space-delimited list pairing each finding number
with an action (`fix`, `defer`, `skip`). Examples:

- `02:fix 03:fix 01:defer` — fix two, defer one
- `all:fix` — same as the top-level `all`
- `all:defer` — defer everything (record rationale for each)

When the user defers a finding, **always** prompt once for a one-line
rationale unless they included it inline (e.g. `01:defer="hifi-aligned"`).
That rationale lands in the review JSON AND in the rules file (Step 4),
so future reviews know not to re-flag the same pattern.

## Step 3: Fix findings (based on user choice)

### If "all":
Spawn a **background Agent** to fix all findings in parallel:
- The agent receives the full list of findings with file paths, line numbers, descriptions, and proposed fixes
- It groups fixes by file for efficiency
- It commits fixes grouped by category:
  - Security fixes: `fix(review): <description>` with `Wingman-finding: security`
  - Logic fixes: `fix(review): <description>` with `Wingman-finding: logic`
  - Architecture fixes: `fix(review): <description>` with `Wingman-finding: architecture`
  - Lint fixes: detect the project's linter (ruff/eslint/biome), add missing rules, run auto-fix, commit as `chore(lint): add rule for <pattern>`
- The agent also encodes learned patterns into `.claude/rules/review-patterns.md` (Step 4)
- The agent updates the review JSON file when done (Step 5)
- Tell the user: "Background agent is fixing N findings. You can keep working — you'll be notified when it's done."

### If "agreed":
Same as "all" but only fix findings where Claude's assessment is "Agree" (including "Agree, bump severity"). Skip findings where Claude said "Disagree" or "Skip". Run as background agent.

### If "one":
Walk through each finding sequentially. Present each finding using this exact format:

Example:

```markdown
| · # · | · Severity ·   | · Category · | ·                    File                    · | ·                              Claude                              · |
|-------|----------------|--------------|------------------------------------------------|--------------------------------------------------------------------|
| 01/16 | 🔴 CRITICAL    | security     | `hello_world.py:114`                           | Agree — eval() is never safe on user input                         |

​```diff
- result = eval(user_input)
+ try:
+     result = int(user_input)
+ except ValueError:
+     print("Invalid input"); sys.exit(1)
​```

> **y** fix · **n** skip · **all** fix remaining · **stop** done
```

Format rules:
- Single-row markdown table using the same padded header format as the overview table
- Diff block showing the proposed change (red for removals, green for additions)
- Blockquote action bar
- Separator `---` between findings
- Wait for user reply before proceeding to next finding
- Do NOT use AskUserQuestion — this is a conversational inline flow

**When user says "y":**
1. Apply the fix
2. Briefly confirm what was changed (one line)
3. Move to the next finding

**When user says "n":**
1. Mark as skipped
2. Move to the next finding

**When user says "all":**
1. Fix the current finding
2. Spawn a background Agent to fix all remaining findings (same as "all" above)
3. Tell the user: "Background agent is fixing N remaining findings. You can keep working — you'll be notified when it's done."

**When user says "stop":**
1. Stop the walk-through
2. Proceed to Step 4 for everything fixed so far

### If "defer" (or per-row `defer`):
Don't modify code. For each deferred finding:

1. Record a one-line rationale from the user (prompt if not given inline).
2. In the review JSON, set the finding's `resolution: "deferred"` and add
   `rationale: "<user's reason>"`.
3. Append a **Deferrals** entry to `.claude/rules/review-patterns.md` under
   a dedicated `### Known false positives / deferrals` subsection within
   the appropriate category (Logic / Architecture / Security Rules), so
   future reviews from the same reviewer model don't re-flag the pattern.
   Include the commit SHA where the deferred state was recorded.

Deferrals are a first-class resolution — they are NOT "skip". Skip means
"not applicable to this repo"; defer means "legitimate pattern, but the
reviewer doesn't have the context to understand why it's correct".

### If "none":
Skip all fixes. Proceed directly to Step 4 to encode patterns for future prevention.

### Lint findings:
When fixing a lint finding (whether individually or in bulk mode):
1. Detect the project's linter. Check for (in order):
   - `pyproject.toml` with `[tool.ruff]` → ruff
   - `.eslintrc*` or `eslint.config.*` → eslint
   - `biome.json` → biome
   - Other common linter configs
2. Check if an existing rule already covers the finding
3. If no rule exists, add the appropriate rule to the linter config
4. Run the linter with auto-fix to apply the new rule
5. Commit separately: `chore(lint): add rule for <pattern>`

## Step 4: Encode learned patterns

For non-lint findings that were fixed (not skipped), add new entries to `.claude/rules/review-patterns.md` under the appropriate section (Logic Rules, Architecture Rules, or Security Rules).

Each pattern entry should be a single clear sentence that Claude Code can follow. Include enough context to apply the rule but keep it concise. Example:

```markdown
## Logic Rules
- Always check for None before accessing `.metadata` on Lead objects — the field is nullable but commonly assumed present
- QuerySet.update() calls must explicitly set `updated_at=timezone.now()` since it bypasses Model.save()
```

**Cap enforcement:** If the file exceeds 30 patterns, remove the oldest entries from each section. Mention which patterns were archived in the summary.

Commit pattern updates separately:
```
docs(review): add learned patterns from Wingman review
```

## Step 5: Update review files

For each processed review file:
1. Populate the `findings` array with structured entries:
   ```json
   {
     "file": "campaigns/services/lead_service.py",
     "line": 42,
     "category": "logic",
     "severity": "medium",
     "description": "Missing null check on lead.metadata",
     "resolution": "Added guard clause in process_lead()",
     "status": "fixed",
     "commit": "abc1234"
   }
   ```
2. For skipped findings, set `"status": "skipped"`.
3. For deferred findings, set `"status": "deferred"` and include a
   `"rationale"` field with the user's one-line reason. Also include a
   `"pattern_rule"` field pointing at the heading in
   `.claude/rules/review-patterns.md` where the deferral was encoded,
   so future review passes can cross-reference.
4. Set the file's `status` to `"categorized"`.

## Step 6: Summary

Print a summary:

```
Wingman Review Summary
======================
Total findings: N
  - Critical: N | High: N | Medium: N | Low: N

Fixed: N
  - Security: N | Logic: N | Architecture: N | Lint: N
Deferred: N (with rationale encoded to rules)
Skipped: N

New linter rules added: N
New patterns encoded: N (of 30 max)
Patterns archived: N

Commits created:
  - abc1234 fix(review): ...
  - def5678 chore(lint): ...
  - ghi9012 docs(review): ...
```
