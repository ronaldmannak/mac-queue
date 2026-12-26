#!/bin/sh
# Run from the project directory. Supply an isolated DerivedData path.
set -eu
: "${SCHEME:?Set SCHEME}" "${DERIVED_DATA:?Set a task-specific DERIVED_DATA directory}"
exec "$HOME/.local/bin/mac-queue" run build --name "build-$SCHEME-$$" \
    --gb "${GB:-12}" --minutes "${MINUTES:-10}" -- \
    xcodebuild -scheme "$SCHEME" -jobs 4 -derivedDataPath "$DERIVED_DATA" build
