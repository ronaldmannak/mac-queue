# mac-queue

Share one Mac across coding agents, worktrees and SSH clients. A foreground Python wrapper orders jobs, checks available memory and avoids overlapping GPU work. It uses the Python standard library and macOS utilities. No background service is required.

For example, three agents can compile while one runs inference if memory allows. Once an approved benchmark starts, all other queued work waits for it to finish.

| Mode | Default concurrency | Use for |
| --- | --- | --- |
| `build` | Up to three build trees | Compilation only. Limit each command to four workers. |
| `gpu` | One, can overlap builds | Inference, Metal tests, large suites and combined build/test commands |
| `quiet` | Runs alone | Timed benchmarks or jobs requiring an idle Mac, with explicit user approval |

All participants use the **same macOS account on the execution host**. Each Mac has independent local state. Remote clients submit through SSH.

## Install

Requirements include macOS with `/usr/bin/python3` (3.9 or later), `ps`, `vm_stat` and `memory_pressure`. The client uses OpenSSH and a shell that accepts POSIX quoting on the host. Run the following from a checkout on the machine that will execute workloads.

```sh
./install.sh host
~/.local/bin/mac-queue status
~/.local/bin/mac-queue run build --name hello --gb 1 --minutes 1 -- /bin/echo ready
```

The installer copies a single executable to `~/.local/bin`. It leaves the shell profile and SSH settings alone. Commands below assume this directory is on your PATH. Review the [agent instruction templates](instructions/) before opting in.

| Where | Codex | Claude Code |
| --- | --- | --- |
| Execution Mac | `./install.sh host codex` | `./install.sh host claude` |
| Laptop or other SSH client | `./install.sh client codex` | `./install.sh client claude` |

Choosing an agent appends one marked block to `~/.codex/AGENTS.md` or `~/.claude/CLAUDE.md`. Repeating the same install preserves the block. Existing queue rules, symlinks or a different executable require manual review. For project-only rules, install without an agent and copy the relevant snippet into your project's instructions.

**Upgrades** — Drain the queue, resolve holds and back up the previous executable and rules. Move the old executable aside before installing the replacement. Compare existing instruction blocks with the current templates. Avoid mixing versions against the same state. To uninstall, drain the queue, remove only the installed executables and the marked instruction blocks. Configuration and state remain local.

## Submit jobs

```sh
mac-queue status
mac-queue run build --name library --gb 10 --minutes 5 -- swift build -j 4
mac-queue run gpu --name suite --gb 18 --minutes 8 --timeout 900 -- swift test -j 4
```

Choose a unique name, peak memory in whole decimal GB and a duration estimate. Within each priority, jobs wait in arrival order unless moved. A blocked first job also delays compatible jobs behind it. The wrapper waits in the foreground, prints changes in the reason for waiting to stderr, and returns the command's exit code. Keep the entire process tree in the foreground. Nested runs are rejected. `MAC_QUEUE_JOB` contains the active job ID.

- `--minutes` is informational. `--timeout` limits how long to wait for admission in seconds, checked on the polling loop.
- `status` lists job IDs, owners, estimates, elapsed time, plans and blockers. `cancel ID` removes only your held or waiting entry. It cannot stop a running workload.
- Queue errors and cancellations use exit 125, wait timeouts use 124 and CLI usage errors use 2. Commands can return these same codes themselves.

### Priorities and manual moves

Jobs run in **high → medium → low** order. Existing commands default to medium. A high-priority job waits for running work and still needs the usual resources and approvals. A steady stream of higher-priority work can delay low jobs indefinitely.

```sh
mac-queue run build --priority high --name quick-check --gb 5 --minutes 2 -- swift build -j 4
mac-queue priority --label batch --low
mac-queue run gpu --label batch --name full-suite --gb 12 --minutes 10 -- swift test -j 4
mac-queue priority
mac-queue priority --label batch --clear
```

Use the same `--label` across conversations and SSH clients. Labels are explicit, case-sensitive and independent of job names. For a thread default, use `mac-queue priority --owner OWNER --high` with the exact owner shown by `status`, including any `ssh:` prefix. Choose `--high`, `--medium`, `--low` or `--clear`. A job's explicit `--priority` wins, followed by its label default, its owner default and finally medium. Changes affect future submissions. A hold keeps its original label and priority unless the claim overrides the priority.

```sh
mac-queue move ID --priority high --dry-run
mac-queue move ID --priority high
mac-queue move ID1 ID2 --before OTHER_ID
```

`move` accepts waiting IDs in the order given. Use `--priority LEVEL` to join the end of a group, `--front` for first overall, `--back` for the end of medium, or `--last` for the end of low. `--before` and `--after` inherit the target's priority. Add `--dry-run` to preview any move. Running jobs and held plans stay put. Anyone sharing the host account can reorder waiting jobs and set defaults. Cancellation and claims still require the matching owner.

For compatibility, `run --last` means low. Older `last-owners.json` rules are read until the first change saves them in `priorities.json` beside the queue state.

### Track edits without losing the job ID

The ID identifies the reservation. It stays the same when you edit a job. `status` shows its revision and the time since its last edit, for example `rev 2 updated 3m ago [high]`. Older entries start at revision 1. Only explicit changes count. A dry run previews the proposed revision without saving it. Polling, starting a job and being passed by another job leave the revision alone.

```sh
mac-queue update ID --minutes 20 --gb 14 --note 'Added a second input'
mac-queue update ID --priority high
```

Owners can update the name, estimates, note or priority of a waiting job or held plan. Updating several fields at once counts as one revision. A priority change puts a waiting job at the end of the new group. You can also use `move` to reorder waiting jobs. Only held plans accept a new `--plan`. Running jobs cannot be edited.

The foreground wrapper keeps its original command and arguments. Cancel and resubmit if those need to change. For an intentional input change, record it with `update ID --note 'what changed'`. External file edits alone do not create queue revisions.

### Verify a script before launch

```sh
mac-queue run gpu --name smoke --gb 8 --minutes 5 \
  --check-script ./smoke.sh -- /bin/sh ./smoke.sh
```

`--check-script PATH` records the file's absolute path and SHA-256 on the execution Mac at submission. The wrapper checks the same file again immediately before starting the command. If it changed, disappeared or cannot be read, the wrapper exits 125 without starting the command. A claimed plan goes back to held for review. After reviewing the new file, use `mac-queue update ID --check-script PATH` on the hold and obtain approval again before claiming it. A direct run must be resubmitted.

Only the specified file is checked. The wrapper cannot verify that the command uses that file, check its dependencies or prevent writes after the check. Use an absolute host path over SSH. Script paths, hashes and notes are visible in the queue. Keep sensitive information out of them.

### Plan an exclusive run

A hold records a plan immediately without reserving capacity. A claim joins the end of its priority group at claim time. Claims require the same owner and mode. Failure or interruption returns a claimed plan to held status for review.

```sh
mac-queue hold quiet --id latency --name latency-check --gb 24 --minutes 15 \
  --plan 'Verify the release revision, then measure single-stream latency'
```

Only after the user explicitly approves this particular benchmark, run the following in the same session.

```sh
mac-queue run quiet --claim latency --approved -- ./benchmark
```

Direct quiet runs also require `--approved`. The flag records the caller's assertion of approval. The queue cannot independently verify consent or match a command to free-text plans.

### Approve held plans from another thread

Review the IDs, owners, revisions, plans and prerequisites in `mac-queue status`. Only after the user explicitly approves the listed work, record that decision on the host or via `mac-queue-ssh`. For example, if both plans are at revision 1, use

```sh
mac-queue approve latency throughput --revision 1
mac-queue status
```

The batch succeeds only if every ID is held and matches the optional revision. Approving the same revision again preserves its original approval. Status shows the approving session and time. Approved holds still use no capacity. The owner must check prerequisites and claim each job. The queue cannot wake a sleeping agent.

The owner can check once with `mac-queue approval latency` or wait in the foreground. This example assumes prerequisites have passed. The approval ID ties the claim to the exact decision observed by the owner.

```sh
if token=$(mac-queue approval latency --revision 1 --wait 600); then
  mac-queue run quiet --claim latency --approved --approval-id "$token" -- ./benchmark
fi
```

`approval` prints the current approval ID and exits 0 on success. It exits 1 if approval is pending or the wait times out, and 2 if the hold is missing, claimed, replaced during the wait or at a different revision. Use the same SSH helper for both commands when working remotely.

Use `mac-queue revoke latency` to withdraw an unclaimed approval. Edits to the held plan invalidate it. Only the original owner can claim, and normal admission checks still apply. Existing claims using just `--approved` also consume the current decision. Once a centrally approved hold is revoked, edited or returned after an unsuccessful claim, it needs a fresh `approve`. A claim consumes approval when it enters the queue. Revocation cannot stop waiting or running jobs.

The queue trusts sessions sharing the host account to record actual user decisions. Owner labels and approval IDs serve only to coordinate these sessions.

## Use a second machine

Configure an SSH alias such as `studio` for the host account, verify the host key and confirm noninteractive authentication works. Install the host wrapper on the Mac and run `./install.sh client` on the laptop. The client only needs `mac-queue-ssh`.

```sh
export MAC_QUEUE_HOST=studio
# For a terminal or Claude Code session, choose once and keep for subsequent calls.
# Codex automatically supplies CODEX_THREAD_ID, so skip this export in Codex.
export MAC_QUEUE_OWNER="$(uuidgen)"
mac-queue-ssh status
mac-queue-ssh run build --name remote-lib --gb 10 --minutes 5 -- \
  swift build --package-path '/absolute/path/on/host' -j 4
```

The SSH helper sends a quoted argument list and an explicit owner prefixed with `ssh:`. It requires no SSH environment forwarding. `MAC_QUEUE_OWNER` takes precedence over `CODEX_THREAD_ID`. Use a unique label per conversation, with up to 124 letters, digits or `_.:@-` for SSH. Reuse the same helper and label for holds, claims and cancellations. Local shells fall back to their session ID. A remote mutation without an owner fails.

Remote commands start in the host account's home directory. Check the host policy, worktree and revision first. Files are never synchronized automatically. Keep the connection open. After a disconnect, recheck status and running processes before retrying.

## Tune the host

Use `mac-queue defaults` to see all fields. Put just your overrides in `~/.config/mac-queue/config.json` and run `mac-queue config` to validate and display the effective settings. See [example config](examples/config.json). Each invocation reads its configuration once. Invalid settings prevent submissions while status and cancellation remain available.

| Setting | Default | Meaning |
| --- | ---: | --- |
| `max_builds` | 3 | Concurrent build trees, including detected external builds |
| `reserve_gb` | 6 | Extra decimal GB kept free at admission |
| `min_pct` | 15 | Minimum free percentage reported by `memory_pressure -Q`. Override per job with `--min-pct`. |
| `stop_below_pct` | 0 | Runtime memory guard, disabled at zero. Enable per job with `--stop-below-pct 10`. |
| `monitor_seconds` | 4 | Interval between runtime checks in seconds |
| `large_process_mib` | 512 | RSS threshold for processes matching `large_prefixes` |

Numbers are whole integers. Percentages are at most 100. Only the reserve and runtime stop threshold can be zero. Admission requires enough free and file-backed pages for the job, the reserve and the **full** estimates of running jobs. This conservative check can count some memory twice.

Process rules use case-insensitive executable basenames from `ps`. Override `build_names`, `test_names`, `test_suffixes`, `model_names`, `model_prefixes` or `large_prefixes` with arrays of strings. Each supplied array replaces that entire list. An empty array disables that matcher. GPU jobs wait for recognized model or test processes. Quiet jobs also wait for recognized builds.

**Optional runtime guard.** A monitored job starts in its own process group. If the pressure-free percentage drops below the threshold or a memory probe fails, the wrapper sends TERM to that group, waits two seconds, then sends KILL to survivors. Use only for noninteractive workloads that tolerate interruption. The highest applicable stop threshold from the host, hold and run wins. Admission also requires at least that percentage. This measurement is system-wide and differs from the fraction of unused RAM.

## Limits and recovery

This is cooperative scheduling for trusted agents. Owner labels prevent accidental cross-thread cancellation, but anyone sharing the account can choose a label. The wrapper relies on accurate estimates and mode selection. Worker limits come from the build command. Process detection is heuristic and does not measure actual GPU utilization. Outside apps can start after admission. Check the machine again before each measurement and maintain workload-specific safeguards.

Queue state lives in `~/Library/Application Support/Codex/mac-queue/`. A mutex protects atomic JSON updates. The wrapper and foreground child share a lease lock, allowing stale jobs to be reclaimed after the lock closes. Avoid detached jobs and children that close inherited descriptors. Never manually clear live locks. Names, plans and owner labels appear in local state, so keep secrets out of them. The queue does not persist command lines.

## Examples and tests

- [Xcode build](examples/xcode-build.sh) with isolated DerivedData
- [MLX benchmark wrapper](examples/mlx-benchmark.sh) with explicit approval and memory monitoring
- [Remote Swift build](examples/remote-execution.sh) with revision checks

```sh
/usr/bin/python3 -I tests/check.py
/usr/bin/python3 -I tests/integration.py
```

The first suite uses simulated checks and short dummy processes. The second installs into temporary homes, exercises an offline SSH substitute and reads real macOS system probes. Neither suite submits work to the installed queue.

[MIT license](LICENSE)
