## Run benchmarks on the shared Mac

- Default to the shared Mac for benchmarks, including their prerequisites. Keep ordinary tests local unless the user requests the shared Mac. Honor explicit machine choices.
- Use the configured SSH alias (default `studio`). Read the host queue policy with `ssh "${MAC_QUEUE_HOST:-studio}" 'cat ~/.claude/CLAUDE.md'`. Then run `~/.local/bin/mac-queue-ssh status`. Follow the host's current rules. Check running, waiting and held jobs before submitting.
- Verify the remote worktree, revision and relevant local edits before running anything. Use absolute remote paths. Commands start in the remote home directory.
- Submit all remote builds, GPU jobs, large suites and benchmarks using `~/.local/bin/mac-queue-ssh run MODE --name NAME --gb GB --minutes MIN -- COMMAND ARGS...`. Use the same helper for holds, claims and cancellations. Keep the SSH session and the complete workload in the foreground until completion.
- Timed benchmarks require specific user approval before using `quiet` with `--approved`. Never bypass the queue, start a second copy after a disconnect without checking status, or silently fall back to local execution.
- Generate a unique `MAC_QUEUE_OWNER` with `uuidgen` once per conversation. Pass that same value to every queue invocation, even across separate shell calls.
- Use the default priority unless the user specifies a priority or workload label. Pass `--priority high|medium|low` or `--label NAME` before `--`. Only reorder jobs or change persistent defaults at the user’s request.
- A job ID is stable across edits. Check the revision in status. Use `~/.local/bin/mac-queue-ssh update ID --note 'what changed'` after intentional input edits. Resubmit if the command changes. For a fixed script, use `--check-script PATH` on submission and review any mismatch before retrying.
