#!/usr/bin/env python3
"""Verify the review-round cap and the other v8 push gates.

Spec 005: up to hook v7 every push to a non-main branch was reviewed, so a PR
collected round after round, the late ones trivia, and ``WINGMAN_MODE`` was
documented but never read by the hook. v8 reviews a push only when the mode is
not off, fewer than ``WINGMAN_MAX_ROUNDS`` counted rounds are recorded for the
branch, the diff differs from the last counted round's, and (when ``gh`` can
tell) the branch has an open PR that is not a draft.

Like ``verify-prompt-delivery.py``, this runs the WHOLE hook in a scratch git
repo against stand-in ``codex`` and ``gh`` binaries placed first on PATH, in
the foreground so the artifact exists when the hook returns. Every case runs
under ``bash -u``, with each distinct bash found (``/bin/bash`` is 3.2 on
macOS), and the local skip paths again under ``set -euo pipefail``. One case
runs the hook unmodified, review in the background, to check the push returns
at once with status 0.

Run: ``python3 scripts/verify-round-cap.py``  ·  exit 0 = green, 1 = mismatch.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

REPO = pathlib.Path(__file__).resolve().parents[1]
HOOK = REPO / "assets" / "pre-push.sample"
# The hook launches the review in the background and records its pid; most
# cases run it in the foreground instead, so there is no pid to record.
BACKGROUND = "        _wingman_run &\n        _wingman_bg_pid=$!\n"
FOREGROUND = "        _wingman_run\n        _wingman_bg_pid=\"\"\n"

# A codex that reviews (optionally slowly), or fails like a logged-out codex.
FAKE_CODEX = r"""#!/bin/bash
cat > /dev/null
[ -n "${FAKE_CODEX_SLEEP:-}" ] && sleep "$FAKE_CODEX_SLEEP"
if [ "${FAKE_CODEX:-}" = "401" ]; then
  echo "ERROR: unexpected status 401 Unauthorized"
  exit 1
fi
echo "OpenAI Codex v0.172.0"
echo "Looks fine."
exit 0
"""

# `gh pr list` prints $FAKE_GH_PR (the JSON real gh prints), or fails when it
# is "error" (gh not logged in, offline, not a GitHub remote). `gh pr checks`
# always fails with no output, which the CI block records as UNKNOWN.
FAKE_GH = r"""#!/bin/bash
case "$1 $2" in
  "pr list")
    [ "${FAKE_GH_PR:-}" = "error" ] && { echo "gh: not logged in" >&2; exit 4; }
    printf '%s\n' "${FAKE_GH_PR:-[]}"
    ;;
  *) exit 1 ;;
esac
"""

READY = json.dumps([{"number": 7, "isDraft": False}])
DRAFT = json.dumps([{"number": 7, "isDraft": True}])
NO_PR = "[]"


def find_bashes() -> list[str]:
    """Every distinct bash on this machine (by version)."""
    seen, out = set(), []
    for cand in ("/bin/bash", shutil.which("bash")):
        if not cand or not os.path.exists(cand):
            continue
        ver = subprocess.run([cand, "-c", "echo $BASH_VERSION"], capture_output=True, text=True).stdout.strip()
        if ver not in seen:
            seen.add(ver)
            out.append(cand)
    return out


class Repo:
    """A scratch repo on a feature branch, with stand-in codex and gh."""

    def __init__(self, bash: str, flags: tuple[str, ...] = ("-u",)):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="wingman-cap-"))
        self.work, self.bin = self.tmp / "repo", self.tmp / "bin"
        self.work.mkdir()
        self.bin.mkdir()
        (self.bin / "codex").write_text(FAKE_CODEX)
        (self.bin / "gh").write_text(FAKE_GH)
        for f in self.bin.iterdir():
            f.chmod(0o755)
        hook_text = HOOK.read_text()
        if hook_text.count(BACKGROUND) != 1:
            raise SystemExit(f"FAIL: the background launch must appear exactly once in {HOOK}")
        self.fg_hook = self.tmp / "pre-push-fg"
        self.fg_hook.write_text("#!/bin/bash\n" + hook_text.replace(BACKGROUND, FOREGROUND))
        self.bg_hook = self.tmp / "pre-push"
        self.bg_hook.write_text("#!/bin/bash\n" + hook_text)
        self.bash, self.flags = bash, flags
        self.n = 0
        self.git("init", "-q", "-b", "main")
        (self.work / ".gitignore").write_text(".reviews/\n")
        self.commit("base")
        self.git("checkout", "-q", "-b", "feat/x")
        self.commit("first change")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.work), "-c", "user.email=t@e", "-c", "user.name=t", *args],
                              check=True, capture_output=True, text=True).stdout

    def commit(self, msg: str) -> None:
        self.n += 1
        (self.work / f"f{self.n}.txt").write_text(f"{msg}\n")
        self.git("add", "-A", ".")
        self.git("commit", "-q", "-m", msg)

    def diff_sha(self) -> str:
        diff = subprocess.run(["git", "-C", str(self.work), "diff", "--no-ext-diff", "--no-color", "main...HEAD"],
                              check=True, capture_output=True).stdout
        return subprocess.run(["git", "-C", str(self.work), "hash-object", "--stdin"], input=diff,
                              check=True, capture_output=True).stdout.decode().strip()

    def artifacts(self) -> list[pathlib.Path]:
        d = self.work / ".reviews"
        return sorted(a for a in d.glob("*.json") if not a.name.startswith("_")) if d.is_dir() else []

    def ledger(self) -> dict:
        return json.loads((self.work / ".reviews" / "_convergence.json").read_text())

    def env(self, **extra: str) -> dict:
        env = dict(os.environ)
        for var in ("WINGMAN_MODE", "WINGMAN_MAX_ROUNDS", "WINGMAN_FORCE", "WINGMAN_MODEL", "WINGMAN_BASE",
                    "WINGMAN_REVIEWER", "FAKE_CODEX", "FAKE_CODEX_SLEEP"):
            env.pop(var, None)
        env.update(PATH=f"{self.bin}{os.pathsep}{env['PATH']}", WINGMAN_REVIEWER="codex", FAKE_GH_PR=READY)
        env.update(extra)
        return env

    def push(self, flags: tuple[str, ...] | None = None, **extra: str) -> tuple[int, list[str], list[pathlib.Path]]:
        """Run the hook once; return (exit status, stderr lines, NEW artifacts)."""
        before = set(self.artifacts())
        # Distinct artifact timestamps: the hook names files by the second.
        time.sleep(1.05)
        proc = subprocess.run([self.bash, *(self.flags if flags is None else flags), str(self.fg_hook)],
                              cwd=self.work, env=self.env(**extra), capture_output=True, text=True)
        new = [a for a in self.artifacts() if a not in before]
        return proc.returncode, [ln for ln in proc.stderr.splitlines() if ln.strip()], new

    def markers(self) -> list[pathlib.Path]:
        d = self.work / ".reviews"
        return sorted(d.glob("_inflight-*.json")) if d.is_dir() else []

    def bg_push(self, log_name: str, **extra: str) -> tuple[int, float]:
        """Run the UNMODIFIED hook (review in the background); return (status, seconds)."""
        t0 = time.time()
        # Output to a file, not a pipe: the background job inherits the hook's
        # stderr, and a pipe would make this wait for the review, as git does not.
        with open(self.tmp / log_name, "w") as log:
            proc = subprocess.run([self.bash, *self.flags, str(self.bg_hook)], cwd=self.work,
                                  env=self.env(**extra), stdout=log, stderr=log)
        return proc.returncode, time.time() - t0

    def log_lines(self, log_name: str) -> list[str]:
        return [ln for ln in (self.tmp / log_name).read_text().splitlines() if ln.strip()]

    def wait_idle(self, timeout: float = 60) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline and self.markers():
            time.sleep(0.2)

    def cleanup(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)


def check(label: str, cond: bool, detail: object = "") -> bool:
    print(f"  {'PASS' if cond else 'FAIL'}  {label}{'' if cond else f' — {detail}'}")
    return cond


def reviewed(res, label: str) -> bool:
    rc, err, new = res
    return check(f"{label}: reviewed", rc == 0 and len(new) == 1, (rc, err, [a.name for a in new]))


def skipped(res, label: str, needle: str) -> bool:
    rc, err, new = res
    return check(f"{label}: skipped with one line containing {needle!r}",
                 rc == 0 and not new and len(err) == 1 and err[0].startswith("Wingman: review skipped")
                 and needle in err[0], (rc, err, [a.name for a in new]))


def art(path: pathlib.Path) -> dict:
    return json.loads(path.read_text())


def suite(bash: str) -> bool:
    ok = True
    ver = subprocess.run([bash, "-c", "echo $BASH_VERSION"], capture_output=True, text=True).stdout.strip()
    print(f"\n=== {bash} (bash {ver}), every run under -u ===")

    print("default mode is advisory: one round per branch")
    r = Repo(bash)
    res = r.push()
    ok &= reviewed(res, "push 1")
    a = art(res[2][0])
    ok &= check("artifact records mode advisory, max_rounds 1",
                a["convergence"]["mode"] == "advisory" and a["convergence"]["max_rounds"] == 1, a["convergence"])
    ok &= check("[ROUND CAP] notice on the last allowed round",
                any(n.startswith("[ROUND CAP] Round 1 of 1") for n in a["notices"]), a["notices"])
    ok &= check("ledger round carries the diff fingerprint", r.ledger()["rounds"][0]["diff_sha"] == r.diff_sha(),
                r.ledger()["rounds"][0])
    r.commit("second change")
    ok &= skipped(r.push(), "push 2 (new diff)", "round cap reached (1 of 1")
    r.cleanup()

    print("strict mode from the .wingman-mode file: two rounds")
    r = Repo(bash)
    (r.work / ".wingman-mode").write_text("Strict\n")
    ok &= reviewed(r.push(), "push 1")
    r.commit("c2")
    res = r.push()
    ok &= reviewed(res, "push 2")
    ok &= check("round 2 is the last: [ROUND CAP] 2 of 2",
                any(n.startswith("[ROUND CAP] Round 2 of 2 (strict") for n in art(res[2][0])["notices"]))
    r.commit("c3")
    ok &= skipped(r.push(), "push 3", "round cap reached (2 of 2")
    r.cleanup()

    print("WINGMAN_MAX_ROUNDS: env beats the .wingman-max-rounds file, which beats the mode")
    r = Repo(bash)
    (r.work / ".wingman-max-rounds").write_text("2\n")
    ok &= reviewed(r.push(), "file 2, push 1")
    r.commit("c2")
    ok &= reviewed(r.push(), "file 2, push 2 (advisory alone would stop at 1)")
    r.commit("c3")
    ok &= skipped(r.push(), "file 2, push 3", "round cap reached (2 of 2")
    ok &= reviewed(r.push(WINGMAN_MAX_ROUNDS="3"), "env 3 overrides the file")
    r.commit("c4")
    ok &= skipped(r.push(WINGMAN_MAX_ROUNDS="1"), "env 1 overrides the file", "round cap reached (3 of 1")
    r.cleanup()
    r = Repo(bash)
    ok &= skipped(r.push(WINGMAN_MAX_ROUNDS="0"), "cap 0", "round cap reached (0 of 0")
    res = r.push(WINGMAN_MAX_ROUNDS="lots")
    ok &= check("a non-number is reported and the mode default used",
                res[0] == 0 and len(res[2]) == 1 and any("not a whole number" in ln for ln in res[1]), res[:2])
    r.cleanup()

    print("an unchanged diff is not reviewed again; WINGMAN_FORCE passes that but never the cap")
    r = Repo(bash)
    ok &= reviewed(r.push(WINGMAN_MODE="strict"), "push 1")
    ok &= skipped(r.push(WINGMAN_MODE="strict"), "push 2, same diff", "unchanged since round 1")
    r.git("commit", "-q", "--allow-empty", "-m", "empty")
    ok &= skipped(r.push(WINGMAN_MODE="strict"), "push 3, new commit but same diff", "unchanged since round 1")
    ok &= reviewed(r.push(WINGMAN_MODE="strict", WINGMAN_FORCE="1"), "push 4, forced")
    ok &= skipped(r.push(WINGMAN_MODE="strict", WINGMAN_FORCE="1"), "push 5, forced, at the cap",
                  "round cap reached (2 of 2")
    r.cleanup()

    print("failed reviews are not rounds: they neither use up the cap nor count as the last diff")
    r = Repo(bash)
    for i in (1, 2, 3):
        rc, err, new = r.push(FAKE_CODEX="401")
        ok &= check(f"failing push {i}: ran, recorded as review_failed",
                    rc == 0 and len(new) == 1 and art(new[0])["status"] == "review_failed", (rc, err))
    ok &= check("no counted rounds", r.ledger()["rounds"] == [], r.ledger()["rounds"])
    ok &= reviewed(r.push(), "the first good review still runs")
    r.cleanup()

    print("PR gate: no open PR or a draft skips; gh unusable reviews; WINGMAN_FORCE passes")
    r = Repo(bash)
    ok &= skipped(r.push(FAKE_GH_PR=NO_PR), "no open PR", "no open PR for feat/x")
    ok &= skipped(r.push(FAKE_GH_PR=DRAFT), "draft PR", "PR #7 is a draft")
    ok &= check("skips recorded nothing", not (r.work / ".reviews" / "_convergence.json").exists())
    res = r.push(FAKE_GH_PR=DRAFT, WINGMAN_FORCE="1", WINGMAN_MAX_ROUNDS="9")
    ok &= reviewed(res, "draft, forced")
    ok &= check("forced draft review knows its PR", art(res[2][0])["ci_status"]["pr_number"] == "7",
                art(res[2][0])["ci_status"])
    r.commit("c2")
    ok &= reviewed(r.push(FAKE_GH_PR=NO_PR, WINGMAN_FORCE="yes", WINGMAN_MAX_ROUNDS="9"), "no PR, forced")
    r.commit("c3")
    ok &= reviewed(r.push(FAKE_GH_PR="error", WINGMAN_MAX_ROUNDS="9"), "gh fails, cannot tell")
    r.cleanup()

    print("WINGMAN_MODE=off never reviews, even forced")
    r = Repo(bash)
    ok &= skipped(r.push(WINGMAN_MODE="off"), "env off", "WINGMAN_MODE is off")
    ok &= skipped(r.push(WINGMAN_MODE="off", WINGMAN_FORCE="1"), "env off, forced", "WINGMAN_MODE is off")
    (r.work / ".wingman-mode").write_text("OFF\n")
    ok &= skipped(r.push(), "file OFF", "WINGMAN_MODE is off")
    ok &= reviewed(r.push(WINGMAN_MODE="advisory"), "env advisory overrides the file")
    r.cleanup()
    r = Repo(bash)
    res = r.push(WINGMAN_MODE="loud")
    ok &= check("an unknown mode is reported in exactly one line and treated as advisory",
                res[0] == 0 and len(res[2]) == 1 and art(res[2][0])["convergence"]["mode"] == "advisory"
                and len(res[1]) == 1 and "unknown WINGMAN_MODE" in res[1][0], res[:2])
    res = r.push(WINGMAN_MODE="loud", WINGMAN_MAX_ROUNDS="x")
    ok &= skipped(res, "unknown mode and bad cap, at the cap", "round cap reached (1 of 1")
    ok &= check("  ...and that one line carries both warnings",
                len(res[1]) == 1 and "unknown WINGMAN_MODE" in res[1][0] and "not a whole number" in res[1][0], res[1])
    r.cleanup()

    print("mode off and a reached cap cost no diff")
    r = Repo(bash)
    real_git = shutil.which("git")
    git_log = r.tmp / "git.log"
    (r.bin / "git").write_text(f'#!/bin/bash\nprintf "%s\\n" "$*" >> "{git_log}"\nexec "{real_git}" "$@"\n')
    (r.bin / "git").chmod(0o755)
    ok &= skipped(r.push(WINGMAN_MODE="off"), "off", "WINGMAN_MODE is off")
    ok &= skipped(r.push(WINGMAN_MAX_ROUNDS="0"), "cap 0", "round cap reached")
    logged = git_log.read_text() if git_log.exists() else ""
    ok &= check("no git diff was run", " diff " not in f" {logged} " and not logged.startswith("diff"), logged)
    ok &= reviewed(r.push(), "a review does fingerprint the diff")
    ok &= check("  ...with --no-textconv", "--no-textconv" in git_log.read_text(), git_log.read_text())
    r.cleanup()

    print("a ledger of the wrong shape is started fresh, keeping other branches")
    r = Repo(bash)
    (r.work / ".reviews").mkdir(exist_ok=True)
    (r.work / ".reviews" / "_convergence.json").write_text(json.dumps(
        {"branch": "feat/x", "rounds": {"oops": 1}, "convergence": [],
         "other_branches": {"feat/y": {"rounds": [{"round": 1}], "convergence": {}}}}))
    ok &= reviewed(r.push(), "rounds not a list")
    led = r.ledger()
    ok &= check("ledger: one fresh round, feat/y kept",
                [x["round"] for x in led["rounds"]] == [1]
                and led["other_branches"]["feat/y"]["rounds"] == [{"round": 1}], led)
    r.cleanup()

    print("rounds are counted per branch, across branch switches")
    r = Repo(bash)
    ok &= reviewed(r.push(), "feat/x push 1")
    r.git("checkout", "-q", "-b", "feat/y", "main")
    r.commit("y1")
    ok &= reviewed(r.push(), "feat/y push 1 (its own count)")
    r.git("checkout", "-q", "feat/x")
    r.commit("x2")
    ok &= skipped(r.push(), "feat/x push 2", "round cap reached (1 of 1")
    ok &= reviewed(r.push(WINGMAN_MODE="strict"), "feat/x push 3 in strict")
    led = r.ledger()
    ok &= check("ledger: feat/x on top with 2 rounds, feat/y parked with 1",
                led["branch"] == "feat/x" and [x["round"] for x in led["rounds"]] == [1, 2]
                and len(led["other_branches"]["feat/y"]["rounds"]) == 1, led)
    r.cleanup()

    print("a review still running counts toward the cap and the unchanged-diff check")
    r = Repo(bash)
    sleeper = subprocess.Popen(["sleep", "60"])
    try:
        (r.work / ".reviews").mkdir(exist_ok=True)
        marker = r.work / ".reviews" / "_inflight-feat-x-other.json"
        marker.write_text(json.dumps({"branch": "feat/x", "pid": sleeper.pid, "diff_sha": r.diff_sha()}))
        # Another branch's marker never counts here.
        (r.work / ".reviews" / "_inflight-feat-x-y.json").write_text(
            json.dumps({"branch": "feat/x-y", "pid": sleeper.pid, "diff_sha": "z"}))
        ok &= skipped(r.push(), "advisory, one running", "0 done + 1 running of 1")
        ok &= skipped(r.push(WINGMAN_MODE="strict"), "strict, same diff running", "same diff is still running")
        r.commit("c2")
        ok &= reviewed(r.push(WINGMAN_MODE="strict"), "strict, new diff, one running")
        ok &= check("the finished review removed only its own marker",
                    [m.name for m in r.markers()] == ["_inflight-feat-x-other.json", "_inflight-feat-x-y.json"],
                    [m.name for m in r.markers()])
    finally:
        sleeper.kill()
        sleeper.wait()
    r.commit("c3")
    ok &= reviewed(r.push(WINGMAN_MODE="strict", WINGMAN_MAX_ROUNDS="3"), "marker of a dead process ignored")
    ok &= check("  ...and removed", not r.markers(), [m.name for m in r.markers()])
    r.cleanup()

    print("the local skip paths are safe under set -euo pipefail")
    strict_flags = ("-e", "-u", "-o", "pipefail")
    r = Repo(bash, flags=strict_flags)
    ok &= skipped(r.push(WINGMAN_MODE="off"), "off", "WINGMAN_MODE is off")
    ok &= skipped(r.push(WINGMAN_MAX_ROUNDS="0"), "cap 0", "round cap reached")
    (r.work / ".reviews").mkdir(exist_ok=True)
    (r.work / ".reviews" / "_convergence.json").write_text(json.dumps(
        {"branch": "feat/x", "rounds": [{"round": 1, "diff_sha": r.diff_sha()}], "convergence": {}}))
    ok &= skipped(r.push(WINGMAN_MODE="strict"), "unchanged diff", "unchanged since round 1")
    (r.work / ".reviews" / "_convergence.json").write_text("{not json")
    rc, err, _new = r.push(WINGMAN_MODE="off", WINGMAN_BASE="no-such-base")
    ok &= check("corrupt ledger and a missing base still exit 0", rc == 0, (rc, err))
    r.cleanup()

    print("unmodified hook, review in the background, under set -euo pipefail")
    r = Repo(bash, flags=strict_flags)
    rc, took = r.bg_push("bg.log", FAKE_CODEX_SLEEP="3")
    ok &= check("push returns at once with status 0", rc == 0 and took < 1.5, (rc, took))
    marks = r.markers()
    ok &= check("one in-flight marker written", len(marks) == 1, [m.name for m in marks])
    if marks:
        time.sleep(0.5)
        mark = json.loads(marks[0].read_text())
        ok &= check("  ...claimed with the review's own live pid",
                    isinstance(mark.get("pid"), int) and mark["pid"] != os.getpid() and mark["branch"] == "feat/x", mark)
    ok &= skipped(r.push(), "a second push while it runs", "0 done + 1 running of 1")
    r.wait_idle()
    ok &= check("background review landed and removed its marker", not r.markers() and len(r.artifacts()) == 1)
    r.cleanup()

    print("overlapping background reviews: the cap holds")
    for mode, cap, pushes in (("strict", 2, 4), ("advisory", 1, 3)):
        r = Repo(bash, flags=strict_flags)
        lines = []
        for i in range(pushes):
            if i:
                r.commit(f"overlap {i}")
                time.sleep(1.05)  # artifacts are named by the second
            rc, _took = r.bg_push(f"o{i}.log", WINGMAN_MODE=mode, FAKE_CODEX_SLEEP="6")
            lines.append(r.log_lines(f"o{i}.log"))
        caps = sum(1 for ls in lines if len(ls) == 1 and f"running of {cap}," in ls[0])
        ok &= check(f"{mode}: {pushes} quick pushes, each a new diff, {pushes - cap} hit the cap at once",
                    caps == pushes - cap, lines)
        r.wait_idle()
        time.sleep(0.5)
        ok &= check(f"{mode}: exactly {cap} review(s) ran, no marker left",
                    len(r.artifacts()) == cap and not r.markers(),
                    ([a.name for a in r.artifacts()], [m.name for m in r.markers()]))
        r.cleanup()
    return ok


def main() -> int:
    ok = True
    for bash in find_bashes():
        ok &= suite(bash)
    print("\nverify-round-cap:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
