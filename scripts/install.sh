#!/usr/bin/env bash
set -euo pipefail

# --- Parse flags ---
FORCE_REINSTALL=0
for arg in "$@"; do
    case "$arg" in
        --force|--reinstall)
            FORCE_REINSTALL=1
            ;;
        -h|--help)
            cat <<'USAGE'
Usage: install.sh [--force]

Options:
  --force, --reinstall   Unconditionally replace any existing Wingman block
                         in the pre-push hook, even if the installed version
                         is up to date.
USAGE
            exit 0
            ;;
        *)
            echo "Unknown argument: $arg" >&2
            echo "Try: install.sh --help" >&2
            exit 2
            ;;
    esac
done

echo "Wingman: Installing review feedback loop..."
echo ""

# --- Detect git repo ---
if ! git rev-parse --git-dir > /dev/null 2>&1; then
    echo "Error: Not a git repository."
    exit 1
fi

# Resolve repo root early — used by both the hook installer (relative
# symlinks) and the exemption-sample copier (must land at repo root).
REPO_ROOT=$(git rev-parse --show-toplevel)

# --- Detect hooks directory ---
HOOKS_DIR=""
CUSTOM_HOOKS_PATH=$(git config core.hooksPath 2>/dev/null || true)

if [ -n "$CUSTOM_HOOKS_PATH" ]; then
    HOOKS_DIR="$CUSTOM_HOOKS_PATH"
elif [ -d ".git-hooks" ]; then
    HOOKS_DIR=".git-hooks"
elif [ -d ".githooks" ]; then
    HOOKS_DIR=".githooks"
elif [ -d ".husky" ]; then
    HOOKS_DIR=".husky"
else
    HOOKS_DIR=".git/hooks"
fi

echo "Hooks directory: $HOOKS_DIR"

# --- Install pre-push hook (append to existing) ---
HOOK_FILE="$HOOKS_DIR/pre-push"
MARKER="# --- Wingman: Codex review (non-blocking) ---"

# Single source of truth for the hook block: assets/pre-push.sample.
# install.sh only orchestrates append/create logic; the hook content
# itself lives in one canonical file so docs and runtime stay in sync.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WINGMAN_SAMPLE="$SCRIPT_DIR/../assets/pre-push.sample"

if [ ! -f "$WINGMAN_SAMPLE" ]; then
    echo "Error: canonical hook block not found at $WINGMAN_SAMPLE" >&2
    echo "       Reinstall the wingman pack: npx skills add ashbrener/wingman" >&2
    exit 1
fi

# --- Helpers: extract version stamps ---
# Block format embeds `# wingman-hook-version: N` near the top. v1 (the
# original release) had no stamp at all, so absence == 1.
_extract_version() {
    # $1: file path
    local _v
    _v=$(grep -m1 -E "^[[:space:]]*#[[:space:]]*wingman-hook-version:[[:space:]]*[0-9]+" "$1" 2>/dev/null \
        | sed -E "s/^[[:space:]]*#[[:space:]]*wingman-hook-version:[[:space:]]*([0-9]+).*/\1/")
    if [ -z "$_v" ]; then
        echo "1"
    else
        echo "$_v"
    fi
}

SAMPLE_VERSION=$(_extract_version "$WINGMAN_SAMPLE")

# Both markers are matched case-insensitively: a real v4 hook ends its block
# with "# --- end Wingman ---". The old `sed '/start/,/# --- End Wingman ---/d'`
# matched the end case-sensitively, found none, and deleted from the start
# marker to the END OF THE FILE, silently taking the user's own hook lines
# (a test call, another script) with it.
WINGMAN_END_MARKER="# --- end wingman ---"

_print_without_wingman_block() {
    # $1: file, $2: start marker (lowercase). Prints the file minus every
    # Wingman block. Exits 1, printing nothing useful, when a block has no
    # end marker: never guess where it ends.
    awk -v start="$2" -v end="$WINGMAN_END_MARKER" '
        { l = tolower($0) }
        !inblock && index(l, start) { inblock = 1; next }
        inblock { if (index(l, end)) inblock = 0; next }
        { print }
        END { exit inblock ? 1 : 0 }
    ' "$1"
}

_backup_hook() {
    # $1: hook file. Copies it to <git dir>/wingman-backups/<name>.bak-<timestamp>
    # before any rewrite or removal. Under .git/, never beside the hook: a
    # hooks directory may be tracked (.husky, .githooks, core.hooksPath), and
    # a backup there would be committed.
    local _dir _backup
    _dir="$(git rev-parse --git-common-dir)/wingman-backups"
    mkdir -p "$_dir"
    _backup="$_dir/$(basename "$1").bak-$(date +%Y%m%d-%H%M%S)"
    cp -p "$1" "$_backup"
    echo "Backed up $1 to $_backup"
}

_strip_wingman_block() {
    # $1: file path — removes the Wingman block in place, after a backup.
    # Refuses (exit 1, file untouched) when the block has no end marker.
    local _tmp
    _tmp=$(mktemp -t wingman-hook.XXXXXX)
    if ! _print_without_wingman_block "$1" "# --- wingman: codex review" > "$_tmp"; then
        rm -f "$_tmp"
        echo "Error: the Wingman block in $1 has no end marker ('# --- End Wingman ---')." >&2
        echo "       Refusing to guess where it ends; $1 was NOT changed." >&2
        echo "       Add the end marker after the Wingman block (or remove the block by hand), then re-run." >&2
        exit 1
    fi
    _backup_hook "$1"
    # Trim trailing blank lines so re-append doesn't accumulate whitespace.
    awk 'BEGIN{blank=0} { if ($0 ~ /^[[:space:]]*$/) { blank++ } else { for (i=0;i<blank;i++) print ""; blank=0; print } }' "$_tmp" > "$1"
    rm -f "$_tmp"
}

if [ -f "$HOOK_FILE" ]; then
    if grep -q "$MARKER" "$HOOK_FILE"; then
        INSTALLED_VERSION=$(_extract_version "$HOOK_FILE")
        if [ "$FORCE_REINSTALL" -eq 1 ]; then
            _strip_wingman_block "$HOOK_FILE"
            printf "\n" >> "$HOOK_FILE"
            cat "$WINGMAN_SAMPLE" >> "$HOOK_FILE"
            echo "Pre-push hook: --force replaced Wingman block (was v$INSTALLED_VERSION → now v$SAMPLE_VERSION)."
        elif [ "$INSTALLED_VERSION" -lt "$SAMPLE_VERSION" ]; then
            _strip_wingman_block "$HOOK_FILE"
            printf "\n" >> "$HOOK_FILE"
            cat "$WINGMAN_SAMPLE" >> "$HOOK_FILE"
            echo "Pre-push hook: Upgraded Wingman block (v$INSTALLED_VERSION → v$SAMPLE_VERSION)."
        else
            echo "Pre-push hook: Wingman block already at v$INSTALLED_VERSION (current is v$SAMPLE_VERSION) — skipping."
            echo "  Use 'install.sh --force' to reinstall anyway."
        fi
    else
        printf "\n" >> "$HOOK_FILE"
        cat "$WINGMAN_SAMPLE" >> "$HOOK_FILE"
        echo "Pre-push hook: Appended Wingman block to existing hook (v$SAMPLE_VERSION)."
    fi
else
    mkdir -p "$(dirname "$HOOK_FILE")"
    {
        echo "#!/bin/bash"
        echo ""
        cat "$WINGMAN_SAMPLE"
    } > "$HOOK_FILE"
    echo "Pre-push hook: Created $HOOK_FILE (v$SAMPLE_VERSION)"
fi

chmod +x "$HOOK_FILE"

# --- Symlink if using a custom hooks dir outside .git/hooks ---
if [ "$HOOKS_DIR" != ".git/hooks" ]; then
    GIT_HOOK_LINK=".git/hooks/pre-push"
    RELATIVE_PATH="../../${HOOKS_DIR}/pre-push"
    if [ ! -L "$GIT_HOOK_LINK" ] || [ "$(readlink "$GIT_HOOK_LINK")" != "$RELATIVE_PATH" ]; then
        ln -sf "$RELATIVE_PATH" "$GIT_HOOK_LINK"
        echo "Symlinked: $GIT_HOOK_LINK -> $RELATIVE_PATH"
    fi
fi

# --- Remove old post-commit hook if it has Wingman block ---
OLD_HOOK="$HOOKS_DIR/post-commit"
if [ -f "$OLD_HOOK" ] && grep -q "$MARKER" "$OLD_HOOK"; then
    # Check if the file ONLY contains the Wingman block (plus shebang).
    # An unterminated block is never treated as "everything to the end of the
    # file": that miscounted the user's own lines as Wingman's and removed them.
    if NON_WINGMAN_TEXT=$(_print_without_wingman_block "$OLD_HOOK" "# --- wingman"); then
        NON_WINGMAN_LINES=$(printf '%s\n' "$NON_WINGMAN_TEXT" | grep -cvE '^(#!/|$)' || true)
    else
        NON_WINGMAN_LINES="unterminated"
    fi
    if [ "$NON_WINGMAN_LINES" = "unterminated" ]; then
        echo "Warning: the Wingman block in $OLD_HOOK has no end marker; it was NOT changed."
        echo "  Remove the old Wingman block from $OLD_HOOK by hand."
    elif [ "$NON_WINGMAN_LINES" -eq 0 ]; then
        _backup_hook "$OLD_HOOK"
        rm "$OLD_HOOK"
        # Also remove symlink if it exists
        OLD_LINK=".git/hooks/post-commit"
        [ -L "$OLD_LINK" ] && rm "$OLD_LINK"
        echo "Removed old post-commit hook (was Wingman-only)."
    else
        echo "Warning: post-commit hook has Wingman block from a previous install."
        echo "  It also has other content, so it was NOT removed automatically."
        echo "  You may want to manually remove the Wingman block from $OLD_HOOK."
    fi
fi

# --- Create .reviews/ directory ---
mkdir -p .reviews
touch .reviews/.gitkeep
echo "Created: .reviews/"

# --- Update .gitignore ---
# v3 also ignores the convergence ledger (`.reviews/_convergence.json`) —
# it's runtime state, not source-of-truth. It still matches `.reviews/*.json`,
# but we add an explicit line so a reader skimming the gitignore understands
# why it's there.
if [ -f .gitignore ]; then
    if ! grep -q ".reviews/\*.json" .gitignore; then
        {
            echo ""
            echo "# Wingman review data"
            echo ".reviews/*.json"
            echo ".reviews/_convergence.json"
        } >> .gitignore
        echo "Updated: .gitignore"
    elif ! grep -q ".reviews/_convergence.json" .gitignore; then
        {
            echo ".reviews/_convergence.json"
        } >> .gitignore
        echo "Updated: .gitignore (added _convergence.json)"
    else
        echo ".gitignore: Wingman entry already present — skipping."
    fi
else
    {
        echo "# Wingman review data"
        echo ".reviews/*.json"
        echo ".reviews/_convergence.json"
    } > .gitignore
    echo "Created: .gitignore"
fi

# --- v3: Copy exemption sample (NEVER overwrite user's actual file) ---
# The hook reads `<repo>/.wingman-exemptions.yaml` if it exists. We ship the
# sample at the repo root as `.wingman-exemptions.yaml.sample` so the user
# can `cp` it and customise. We never write `.wingman-exemptions.yaml`
# directly — that's user-managed and committed (or not) at their discretion.
WINGMAN_EXEMPT_SAMPLE_SRC="$SCRIPT_DIR/../assets/.wingman-exemptions.yaml.sample"
WINGMAN_EXEMPT_SAMPLE_DST="$REPO_ROOT/.wingman-exemptions.yaml.sample"
if [ -f "$WINGMAN_EXEMPT_SAMPLE_SRC" ]; then
    if [ ! -f "$WINGMAN_EXEMPT_SAMPLE_DST" ] || [ "$FORCE_REINSTALL" -eq 1 ]; then
        cp "$WINGMAN_EXEMPT_SAMPLE_SRC" "$WINGMAN_EXEMPT_SAMPLE_DST"
        echo "Copied: $WINGMAN_EXEMPT_SAMPLE_DST"
        echo "  (rename to .wingman-exemptions.yaml to activate; v3 hook reads it on push)"
    else
        echo "$WINGMAN_EXEMPT_SAMPLE_DST already present — skipping."
    fi
fi

# --- Create learned patterns rule file ---
RULES_FILE=".claude/rules/review-patterns.md"
if [ ! -f "$RULES_FILE" ]; then
    mkdir -p "$(dirname "$RULES_FILE")"
    cat > "$RULES_FILE" <<'PATTERNS_EOF'
# Learned Patterns from Wingman Reviews

<!-- Wingman: This file is auto-populated by /review:loop and pruned by /review:retro -->
<!-- Maximum 30 patterns. Oldest entries are archived when the cap is reached. -->

## Logic Rules
<!-- Patterns that affect correctness — Claude Code must follow these -->

## Architecture Rules
<!-- Structural patterns — Claude Code must follow these -->

## Security Rules
<!-- Security-sensitive patterns — Claude Code must follow these -->
PATTERNS_EOF
    echo "Created: $RULES_FILE"
else
    echo "$RULES_FILE already exists — skipping."
fi

echo ""
echo "Wingman installed successfully."
echo ""
echo "Next steps:"
echo "  1. Commit the hook and rules file"
echo "  2. Push your branch — your reviewer (WINGMAN_REVIEWER, default codex) runs in background"
echo "  3. Run /review-loop to process findings before opening PR"
echo "  4. Run /review-retro weekly"
