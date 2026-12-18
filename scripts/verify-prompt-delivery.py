#!/usr/bin/env python3
"""Verify that the codex reviewer actually receives the Wingman prompt.

Spec 004: hook v6 ran ``codex review --base B --prompt-file F``. codex has no
``--prompt-file``, so the call failed and the fallback reviewed with no prompt
at all: the exemptions, the related-path audit and every other instruction
were dropped, while the artifact still listed the exemption ids as if codex
had been told. codex takes instructions as a positional PROMPT (``-`` reads
stdin) and refuses ``--base`` together with a PROMPT.

This verifier runs the WHOLE hook, in the foreground, in a scratch git repo,
against stand-in ``codex`` and ``gh`` binaries placed first on PATH. Each
stand-in codex records its argv and stdin, so the check is on what codex was
really handed, not on what the hook says it did.

Run: ``python3 scripts/verify-prompt-delivery.py``  ·  exit 0 = green, 1 = mismatch.
"""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[1]
HOOK = REPO / "assets" / "pre-push.sample"
# The hook launches the review in the background and records its pid; the
# verifier runs it in the foreground instead, so there is no pid to record.
BACKGROUND = "        _wingman_run &\n        _wingman_bg_pid=$!\n"
FOREGROUND = "        _wingman_run\n        _wingman_bg_pid=\"\"\n"

EXEMPTIONS = """exemptions:
  - id: "vendored-skills"
    pattern: "findings in vendored skills"
    rationale: "Vendored upstream; not ours to fix."
"""

# Behaves like codex-cli 0.172.0: a PROMPT (or "-") is accepted, but not
# together with --base; --prompt-file does not exist.
CODEX_CURRENT = r"""#!/bin/bash
printf '%s\n' "$@" >> "$FAKE_LOG/argv"
echo "---" >> "$FAKE_LOG/argv"
for a in "$@"; do
  case "$a" in
    --prompt-file) echo "error: unexpected argument '--prompt-file' found"; echo; echo "Usage: codex review [OPTIONS] [PROMPT]"; exit 2 ;;
  esac
done
has_base=0; has_prompt=0
for a in "$@"; do
  [ "$a" = "--base" ] && has_base=1
  [ "$a" = "-" ] && has_prompt=1
done
if [ $has_base = 1 ] && [ $has_prompt = 1 ]; then
  echo "error: the argument '--base <BRANCH>' cannot be used with '[PROMPT]'"; echo; echo "Usage: codex review --base <BRANCH> [PROMPT]"; exit 2
fi
[ $has_prompt = 1 ] && cat > "$FAKE_LOG/stdin"
echo "OpenAI Codex v0.172.0"
echo "codex"
echo "Looks fine."
exit 0
"""

# An older codex that cannot take a prompt at all.
CODEX_NO_PROMPT = r"""#!/bin/bash
printf '%s\n' "$@" >> "$FAKE_LOG/argv"
echo "---" >> "$FAKE_LOG/argv"
for a in "$@"; do
  if [ "$a" = "-" ]; then
    echo "error: unexpected argument '-' found"; echo; echo "Usage: codex review [OPTIONS]"; exit 2
  fi
done
echo "OpenAI Codex v0.100.0"
echo "codex"
echo "Looks fine."
exit 0
"""

# A codex that takes the prompt but is not logged in: a runtime failure,
# which must NOT be retried as if it were a usage error.
CODEX_401 = r"""#!/bin/bash
printf '%s\n' "$@" >> "$FAKE_LOG/argv"
echo "---" >> "$FAKE_LOG/argv"
cat > /dev/null
echo "ERROR: unexpected status 401 Unauthorized"
exit 1
"""

FAKE_GH = "#!/bin/bash\nexit 1\n"


def run_hook(codex_script: str, model: str | None = None) -> tuple[dict, list[list[str]], str]:
    """Run the hook once; return (artifact, codex invocations, codex stdin)."""
    hook_text = HOOK.read_text()
    if hook_text.count(BACKGROUND) != 1:
        raise SystemExit(f"FAIL: {BACKGROUND.strip()!r} must appear exactly once in {HOOK}")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = pathlib.Path(tmp)
        work, fakebin, log = tmp_path / "repo", tmp_path / "bin", tmp_path / "log"
        for d in (work, fakebin, log):
            d.mkdir()
        (fakebin / "codex").write_text(codex_script)
        (fakebin / "gh").write_text(FAKE_GH)
        for f in fakebin.iterdir():
            f.chmod(0o755)
        # Foreground, so the artifact exists when the hook returns.
        hook = tmp_path / "pre-push"
        hook.write_text("#!/bin/bash\n" + hook_text.replace(BACKGROUND, FOREGROUND))
        git = ["git", "-C", str(work)]
        subprocess.run(git + ["init", "-q", "-b", "main"], check=True)
        subprocess.run(git + ["-c", "user.email=t@e", "-c", "user.name=t",
                              "commit", "-q", "--allow-empty", "-m", "init"], check=True)
        subprocess.run(git + ["checkout", "-q", "-b", "feat/x"], check=True)
        (work / ".wingman-exemptions.yaml").write_text(EXEMPTIONS)
        env = dict(os.environ)
        env.update(PATH=f"{fakebin}{os.pathsep}{env['PATH']}", FAKE_LOG=str(log),
                   WINGMAN_REVIEWER="codex")
        for var in ("WINGMAN_MODE", "WINGMAN_MAX_ROUNDS", "WINGMAN_FORCE"):
            env.pop(var, None)
        env.pop("WINGMAN_MODEL", None)
        if model:
            env["WINGMAN_MODEL"] = model
        subprocess.run(["bash", str(hook)], cwd=work, env=env, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        arts = sorted((work / ".reviews").glob("*.json"))
        arts = [a for a in arts if not a.name.startswith("_")]
        if len(arts) != 1:
            raise SystemExit(f"FAIL: expected one artifact, found {[a.name for a in arts]}")
        calls, cur = [], []
        for ln in (log / "argv").read_text().splitlines():
            if ln == "---":
                calls.append(cur)
                cur = []
            else:
                cur.append(ln)
        stdin = (log / "stdin").read_text() if (log / "stdin").exists() else ""
        return json.loads(arts[0].read_text()), calls, stdin


def check(label: str, cond: bool, detail: object = "") -> bool:
    print(f"  {'PASS' if cond else 'FAIL'}  {label}{'' if cond else f' — {detail}'}")
    return cond


def main() -> int:
    ok = True

    print("current codex (0.172.0 behaviour): prompt goes on stdin")
    art, calls, stdin = run_hook(CODEX_CURRENT)
    ok &= check("codex called once", len(calls) == 1, calls)
    ok &= check("called as `codex review -`, no --base, no --prompt-file",
                calls[:1] == [["review", "-"]], calls)
    ok &= check("codex received the exemption on stdin", "id=vendored-skills" in stdin, stdin[:200])
    ok &= check("codex was told the base branch", 'against the base branch' in stdin and "git diff main...HEAD" in stdin,
                stdin[:200])
    ok &= check("artifact: prompt_delivered true", art["review_outcome"]["prompt_delivered"] is True,
                art["review_outcome"])
    ok &= check("artifact: exemption listed as applied", art["exemptions"] == ["vendored-skills"]
                and art["exemptions_not_delivered"] == [], (art["exemptions"], art["exemptions_not_delivered"]))
    ok &= check("review succeeded", art["review_outcome"]["state"] == "succeeded", art["review_outcome"])

    print("current codex with WINGMAN_MODEL")
    _art, calls, stdin = run_hook(CODEX_CURRENT, model="m-1")
    ok &= check("model passed and prompt still on stdin",
                calls[:1] == [["review", "-c", 'model="m-1"', "-"]] and "id=vendored-skills" in stdin, calls)

    print("older codex that rejects a prompt: falls back, and says so")
    art, calls, _stdin = run_hook(CODEX_NO_PROMPT)
    ok &= check("two calls: prompt, then plain --base", calls == [["review", "-"], ["review", "--base", "main"]], calls)
    ok &= check("artifact: prompt_delivered false", art["review_outcome"]["prompt_delivered"] is False,
                art["review_outcome"])
    ok &= check("artifact: prompt_error recorded",
                "unexpected argument" in (art["review_outcome"]["prompt_error"] or ""), art["review_outcome"])
    ok &= check("artifact: exemption NOT claimed as applied",
                art["exemptions"] == [] and art["exemptions_not_delivered"] == ["vendored-skills"],
                (art["exemptions"], art["exemptions_not_delivered"]))
    ok &= check("artifact: [PROMPT NOT DELIVERED] notice names the exemption",
                any(n.startswith("[PROMPT NOT DELIVERED]") and "vendored-skills" in n for n in art["notices"]),
                art["notices"])
    ok &= check("the fallback review itself still counts", art["review_outcome"]["state"] == "succeeded",
                art["review_outcome"])

    print("codex not logged in: a runtime failure is not retried")
    art, calls, _stdin = run_hook(CODEX_401)
    ok &= check("codex called once", len(calls) == 1, calls)
    ok &= check("review failed, prompt was delivered",
                art["review_outcome"]["state"] == "failed" and art["review_outcome"]["prompt_delivered"] is True,
                art["review_outcome"])

    print("\nverify-prompt-delivery:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
