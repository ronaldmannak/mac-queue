#!/bin/sh
# Run from the intended local revision. The host worktree must already exist.
set -eu
: "${REMOTE_DIR:?Set REMOTE_DIR to an absolute Swift package path on the host}"
case "$REMOTE_DIR" in
    /*) ;;
    *) echo 'REMOTE_DIR must be absolute' >&2; exit 2 ;;
esac
host=${MAC_QUEUE_HOST:-studio}
case "$host" in
    -*|*[!a-zA-Z0-9_.-]*) echo 'Use an SSH alias' >&2; exit 2 ;;
esac
ssh -o BatchMode=yes -- "$host" 'cat ~/.codex/AGENTS.md'
queue="$HOME/.local/bin/mac-queue-ssh"
"$queue" status
changes=$(git status --porcelain)
if [ -n "$changes" ]; then
    echo 'This example requires a clean local worktree.' >&2
    exit 1
fi
revision=$(git rev-parse HEAD)
exec "$queue" run build --name "swift-$$" --gb "${GB:-8}" --minutes "${MINUTES:-5}" -- \
    /bin/sh -ec '
        cd "$1"
        head=$(git rev-parse HEAD)
        changes=$(git status --porcelain)
        if [ "$head" != "$2" ] || [ -n "$changes" ]; then
            echo "Remote worktree changed or revision mismatch" >&2
            exit 1
        fi
        exec swift build -j 4
    ' sh "$REMOTE_DIR" "$revision"
