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


@pytest.mark.parametrize("local,remote,expected", [
    ("old", "new", REMOTE_REF),    # local behind: take the fetched remote
    ("new", "old", LOCAL_REF),     # local ahead: keep local
    ("new", "new", REMOTE_REF),    # equal: local is an ancestor of remote, so remote
    (None, "new", REMOTE_REF),
    ("new", None, LOCAL_REF),
    ("diverged", "new", LOCAL_REF),  # diverged: keep local, never silently drop its commits
    (None, None, None),
])
def test_base_ref_selection(tmp_path, local, remote, expected):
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
        cwd=tmp_path, capture_output=True, text=True, timeout=10,
    )
    if expected is None:
        assert result.returncode == 2
        assert result.stderr.strip() == "github-ci-run: ci/base not found locally or on fork"
    else:
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == expected
