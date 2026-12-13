# ci-offload

Two small, dependency-free tools for keeping CI moving when GitHub-hosted runners are out of capacity:

- **`scripts/github-ci-run`**: overlay a `ci/base` branch (the CI workflow plus this script) onto any ref and push it as
  `ci/run/<slug>` to GitHub, so a ref can run CI without touching the repository's own workflows.
- **`bin/ci-capacity-fallback`** (`bin/ci_capacity_fallback.py`): a policy engine that separates runner *capacity*
  failures from test failures, caps hosted retries per exact `(repo, head_sha, job)`, predicts whether a local isolated
  job would disturb the host's UI, and decides whether to retry hosted, run locally, dispatch to a paid fallback runner
  (WarpBuild) within a budget, or ask a human. Python 3.11+ standard library only; it never reads or logs secrets.

Status: **pre-release, not yet adopted by any consumer.** The first consumers are planned to be `frdminc/sudo-secretspec`
(Apache-2.0) and `frdminc/djbclark-ade`, which hold the copies this repository was extracted from.

## Layout

| Path | What |
|---|---|
| `scripts/github-ci-run` | The overlay script (bash, git only). |
| `bin/ci-capacity-fallback`, `bin/ci_capacity_fallback.py` | The capacity fallback CLI and engine. |
| `config/ci-capacity.toml` | The default policy: hosted retry caps, host-pressure limits, WarpBuild SKUs and budget, and per-repository dispatch opt-ins. **These are one deployment's values**: copy the file and pass your own with `--config`. |
| `examples/dispatch-guard.yml` | The `guard` job a repository adds so a fallback `workflow_dispatch` run can only run an opted-in job on the exact SHA. |
| `tests/` | `pytest` tests (run with `python -I -m pytest -q tests`). |

## How the capacity fallback decides

1. Classify a failed job: no executed steps plus a no-runner annotation is `capacity`, not a test failure.
2. Allow at most `hosted.initial_attempts` hosted attempts, wait `cooldown_seconds`, then one final hosted attempt.
3. If hosted capacity is still unavailable, an isolated local run is admitted only if the host's own pressure signals are
   under the `[local_ui]` limits and the repository opts in.
4. Otherwise a paid fallback runner is considered. It is **fail-closed**: only organization-owned repositories listed in
   `warpbuild.allowed_orgs` qualify, only events in `warpbuild.allowed_events`, only within `monthly_budget_usd` and
   `max_single_job_usd`, and only with an active, scoped, time-limited approval token. The token is read by running an
   external `approval-gate check --gate <name>` binary (`~/.local/bin/approval-gate`, or `ADE_APPROVAL_GATE_BIN` when
   `ADE_APPROVAL_GATE_ALLOW_OVERRIDE=1` is also set). If that binary is absent, the answer is "ask a human".

### Trusted dispatch

`ci-capacity-fallback dispatch-plan` validates a request against the `[[dispatch.opt_in]]` rows (repository, workflow,
fallback jobs, runner labels, hosted-only branches) and prints the `gh workflow run` argv without running it. A
repository, workflow or job with no row is refused. The wire contract is named `ade-ci-fallback-dispatch/v1`.

## Known limits and deviations from the source repositories

- **The engine is extracted unchanged** apart from one docstring and one comment. ADE-flavoured names were kept on purpose
  so the current consumers keep working: the `ade-ci-fallback-dispatch/v1` contract name, the `ADE_APPROVAL_GATE_*`
  environment variables and the `approval-gate` binary. Renaming them is a coordinated change for later.
- `app-savings` reads a `gui-hog` history from ADE and needs ADE installed. Everything else is standalone.
- **`github-ci-run` is portable between macOS and Linux.** The `sudo-secretspec` copy it started from needed Homebrew's
  `gsed`/`ggrep`/`timeout`; it now uses plain `sed`/`grep` and a `run_timeout` helper that falls back to `gtimeout`, then to
  no limit with a warning (the portability fixes proposed in `ShizukuTendCF#44`). It needs `git`, `gh` and `bash`.
- **`github-ci-run` picks `ci/base` by an explicit policy**, `GITHUB_CI_BASE_POLICY`. The default, `keep-local-if-ahead`,
  is the `sudo-secretspec` rule: use the remote-tracking `ci/base` only when the local `ci/base` is an ancestor of it, and keep a
  local branch that is ahead or has diverged. `prefer-remote` is the `djbclark-ade` copy's rule: use the remote-tracking
  `ci/base` whenever it exists, even if local is ahead. Any other value exits 2. `tests/test_github_ci_run.py` pins both.
  The `djbclark-ade` copy also prints a warning when local is behind; this script does not.
- The `djbclark-ade` tests that drive its own `bin/load-watch` and `gui-hog` modules, and its private `bgrun` contract
  test, stay in that repository.
- Hosted-runner behaviour (WarpBuild SKUs and rates) is a snapshot dated 2026-12-01 in `config/ci-capacity.toml`;
  re-check the rates before relying on the budget arithmetic.

## Provenance and credits

| Part | Comes from |
|---|---|
| `scripts/github-ci-run` | The `frdminc/sudo-secretspec` copy (anchoring to the script's own repo, the `ci/base` ancestor check). |
| Portable `sed`/`grep` and `run_timeout` in `github-ci-run` | The approach proposed in [`frdminc/ShizukuTendCF#44`](https://github.com/frdminc/ShizukuTendCF/pull/44) ("github-ci-run: portable sed and timeout (macOS + Linux)"), re-applied here to the `sudo-secretspec` copy. That PR is credited, not merged or superseded: the ShizukuPlus project keeps its existing publisher for its cutover and may evaluate this repository separately later. |
| `ci/base` selection rule `prefer-remote` | The `frdminc/djbclark-ade` copy of `github-ci-run`. |
| `bin/ci_capacity_fallback.py`, `config/ci-capacity.toml`, capacity tests | `frdminc/djbclark-ade`, extracted without behaviour changes (see Known limits). |

Not supported yet, and not promised: trusted workflow selection, immutable run refs, and status reporting to a self-hosted
CI. Those are the criteria the ShizukuPlus lead named for a later evaluation.

## License

Apache-2.0 (see `LICENSE`), REUSE-compliant. Copyright 2026 Freedom Included / Daniel Joseph Barnhart Clark. Both tools
were sole-authored by the copyright holder in `frdminc/sudo-secretspec` and `frdminc/djbclark-ade` and are relicensed here.
