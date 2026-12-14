# SPDX-FileCopyrightText: 2026 Freedom Included / Daniel Joseph Barnhart Clark
# SPDX-License-Identifier: Apache-2.0
"""Exercise scripts/github-ci-run's ci/base selection with real Git commit ancestry.

Rule under test: prefer the local ci/base; use the remote-tracking ci/base instead when it exists and the local
branch is an ancestor of it (a fetch moved it ahead); keep a local branch that is ahead of or has diverged from the
remote; fail with exit 2 when neither exists.
"""
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/github-ci-run"
REMOTE_REF = "refs/remotes/fork/ci/base"
LOCAL_REF = "refs/heads/ci/base"


def _selection_block() -> str:
    text = SCRIPT.read_text()
    start = text.index("local_base=refs/heads/ci/base")
    end = text.index('base_ref=$(git rev-parse --verify "$base_ref^{commit}")')
    return text[start:end]


def _env(policy):
    import os
    env = {k: v for k, v in os.environ.items() if k != "GITHUB_CI_BASE_POLICY"}
    if policy is not None:
        env["GITHUB_CI_BASE_POLICY"] = policy
    return env


@pytest.mark.parametrize("policy,local,remote,expected", [
    # Default policy (keep-local-if-ahead; also the behaviour when the variable is unset).
    (None, "old", "new", REMOTE_REF),    # local behind: take the fetched remote
    (None, "new", "old", LOCAL_REF),     # local ahead: keep local
    (None, "new", "new", REMOTE_REF),    # equal: local is an ancestor of remote, so remote
    (None, None, "new", REMOTE_REF),
    (None, "new", None, LOCAL_REF),
    (None, "diverged", "new", LOCAL_REF),  # diverged: keep local, never silently drop its commits
    (None, None, None, None),
    ("keep-local-if-ahead", "new", "old", LOCAL_REF),
    # prefer-remote (what the djbclark-ade copy does): the remote wins whenever it exists.
    ("prefer-remote", "old", "new", REMOTE_REF),
    ("prefer-remote", "new", "old", REMOTE_REF),
    ("prefer-remote", "diverged", "new", REMOTE_REF),
    ("prefer-remote", "new", None, LOCAL_REF),
    ("prefer-remote", None, "new", REMOTE_REF),
    ("prefer-remote", None, None, None),
])
def test_base_ref_selection(tmp_path, policy, local, remote, expected):
    def git(*args):
        return subprocess.run(["git", "-C", str(tmp_path), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    git("init", "-q")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    commit = ["-c", "core.hooksPath=/dev/null", "commit", "-q", "--allow-empty", "-m"]
    git(*commit, "old")
    commits = {"old": git("rev-parse", "HEAD")}
    git(*commit, "new")
    commits["new"] = git("rev-parse", "HEAD")
    git("checkout", "-q", "-b", "side", commits["old"])
    git(*commit, "diverged")
    commits["diverged"] = git("rev-parse", "HEAD")
    if local:
        git("update-ref", LOCAL_REF, commits[local])
    if remote:
        git("update-ref", REMOTE_REF, commits[remote])
    result = subprocess.run(
        ["bash", "-c", 'set -euo pipefail\nremote=fork\n' + _selection_block() + '\nprintf "%s\\n" "$base_ref"'],
        cwd=tmp_path, capture_output=True, text=True, timeout=10, env=_env(policy),
    )
    if expected is None:
        assert result.returncode == 2
        assert result.stderr.strip() == "github-ci-run: ci/base not found locally or on fork"
    else:
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == expected


def test_script_uses_no_gnu_prefixed_tools():
    """macOS-only names (gsed, ggrep, ...) break the script on Linux; gtimeout appears only as a fallback."""
    import re
    text = SCRIPT.read_text()
    assert not re.search(r"\bg(sed|grep|mktemp|tr|date|stat|awk)\b", text)
    assert [m for m in re.findall(r"\bgtimeout\b", text)] and "for _t in timeout gtimeout" in text


@pytest.mark.parametrize("ref,slug", [
    ("feat/foo:bar", "feat-foo-bar"),
    ("refs/heads//weird  name!", "refs-heads-weird-name"),
    ("v1.2.3", "v1.2.3"),
])
def test_slug_pipeline_is_portable_sed(ref, slug):
    line = next(l for l in SCRIPT.read_text().splitlines() if l.startswith("slug="))
    result = subprocess.run(["bash", "-c", f'ref={ref!r}\n{line}\nprintf "%s" "$slug"'],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stdout == slug


def test_run_timeout_degrades_without_timeout_binary():
    text = SCRIPT.read_text()
    start = text.index("# run_timeout SECS")
    end = text.index("\nwait=1")
    result = subprocess.run(["bash", "-c", "PATH=/nonexistent\n" + text[start:end] + '\nrun_timeout 5 echo ran'],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ran"
    assert "running without a time limit" in result.stderr


def test_unknown_base_policy_is_rejected(tmp_path):
    result = subprocess.run(
        ["bash", "-c", 'set -euo pipefail\nremote=fork\n' + _selection_block()],
        cwd=tmp_path, capture_output=True, text=True, timeout=10, env=_env("remote-wins"),
    )
    assert result.returncode == 2
    assert "GITHUB_CI_BASE_POLICY must be keep-local-if-ahead or prefer-remote" in result.stderr


def _neutralise_block() -> str:
    text = SCRIPT.read_text()
    start = text.index('mkdir -p "$GIT_WORK_TREE/.github/workflows"')
    end = text.index("PYN\n)\n", text.index("<<'PYN'")) + len("PYN\n)\n")
    return text[start:end]


def test_workflow_neutralisation_borrows_pyyaml_through_uv():
    block = _neutralise_block()
    assert "uv run --quiet --no-project --with pyyaml python3" in block
    assert block.index("import yaml") < block.index("uv run")


def test_workflow_neutralisation_deletes_push_workflows_and_keeps_others(tmp_path):
    import shutil
    if subprocess.run(["python3", "-c", "import yaml"], capture_output=True).returncode != 0 and not shutil.which("uv"):
        pytest.skip("needs PyYAML or uv")
    wf = tmp_path / ".github/workflows"
    wf.mkdir(parents=True)
    (wf / "linux-ci.yml").write_text("on: push\njobs: {}\n")
    (wf / "fires.yml").write_text("on: push\njobs: {}\n")  # would fire on a ci/run/** push: deleted
    (wf / "main-only.yml").write_text("on:\n  push:\n    branches: [main]\njobs: {}\n")  # filter excludes ci/run/**
    (wf / "manual.yml").write_text("on: workflow_dispatch\njobs: {}\n")
    result = subprocess.run(["bash", "-c", f'set -euo pipefail\nGIT_WORK_TREE={tmp_path}\n' + _neutralise_block()],
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    assert sorted(p.name for p in wf.iterdir()) == ["linux-ci.yml", "main-only.yml", "manual.yml"]
