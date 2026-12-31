## Shared Mac build and GPU queue

- Check `~/.local/bin/mac-queue status` and use the queue for every heavy job across projects, even when idle. Reading and editing can proceed separately.
- Use `~/.local/bin/mac-queue run MODE --name NAME --gb GB --minutes MIN -- COMMAND ARGS...`. Estimate peak memory in whole decimal GB and duration in minutes. Choose a unique short name.
- Choose `build` for compilation only and cap each build at four workers (Xcode `-jobs 4`, SwiftPM `-j 4`). Use `gpu` for real models, Metal tests, large suites or combined build/test jobs.
- Use `quiet` for timed benchmarks and idle-machine work. Ask the user for approval for that specific run before passing `--approved`. A request to set up the queue gives no benchmark permission.
- To record a plan without starting or blocking, use `~/.local/bin/mac-queue hold quiet --id ID --name NAME --gb GB --minutes MIN --plan 'scope and prerequisites'`. After approval, use `~/.local/bin/mac-queue run quiet --claim ID --approved -- COMMAND ARGS...` with the same owner. Check for existing plans first. Cancel only your own pending jobs.
- Keep the queue wrapper and all work in the foreground and poll until complete. Never nest or bypass the queue. If it fails, resolve the cause or report it. Check outside workloads and keep workload-specific memory guards. Recheck conditions before each measurement.
- Generate a unique `MAC_QUEUE_OWNER` with `uuidgen` once per conversation. Pass that same value to every queue invocation, even across separate shell calls.
- Use the default priority unless the user specifies a priority or workload label. Pass `--priority high|medium|low` or `--label NAME` before `--`. Only reorder jobs or change persistent defaults at the user’s request.
- A job ID is stable across edits. Check the revision in status. Use `~/.local/bin/mac-queue update ID --note 'what changed'` after intentional input edits. Resubmit if the command changes. For a fixed script, use `--check-script PATH` on submission and review any mismatch before retrying.
