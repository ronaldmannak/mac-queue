#!/bin/sh
# Pass the exact local benchmark command and arguments after --approved.
set -eu
if [ "${1:-}" != --approved ] || [ "$#" -lt 2 ]; then
    echo "After user approval: $0 --approved COMMAND [ARGS...]" >&2
    exit 2
fi
shift
: "${GB:?Set GB to the expected peak memory in decimal GB}"
exec "$HOME/.local/bin/mac-queue" run quiet --name "mlx-$$" --gb "$GB" \
    --minutes "${MINUTES:-15}" --stop-below-pct 10 --approved -- "$@"
