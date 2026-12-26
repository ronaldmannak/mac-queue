#!/bin/sh
# Install one role. Agent instructions are opt-in and append-only.
set -eu
umask 077
usage() {
    echo "Usage: ./install.sh host|client [codex|claude]" >&2
    exit 2
}
[ "$#" -ge 1 ] && [ "$#" -le 2 ] || usage
case "$1" in
    host) tool=mac-queue ;;
    client) tool=mac-queue-ssh ;;
    *) usage ;;
esac
case "${2:-}" in
    codex) policy="$HOME/.codex/AGENTS.md" ;;
    claude) policy="$HOME/.claude/CLAUDE.md" ;;
    '') policy='' ;;
    *) usage ;;
esac
cd "$(dirname "$0")"
dest="$HOME/.local/bin/$tool"
if [ -L "$dest" ] || { [ -e "$dest" ] && { [ ! -f "$dest" ] || ! cmp -s "bin/$tool" "$dest"; }; }; then
    echo "Refusing to replace $dest. Review and back up the existing installation first." >&2
    exit 1
fi
append=no
if [ -n "$policy" ]; then
    snippet="instructions/$2-$1.md"
    marker="<!-- mac-queue $1 -->"
    [ -r "$snippet" ] || exit 1
    if [ -L "$policy" ] || { [ -e "$policy" ] && { [ ! -f "$policy" ] || [ ! -r "$policy" ]; }; }; then
        echo "Refusing to modify $policy" >&2
        exit 1
    fi
    if [ -f "$policy" ] && grep -Fq "$marker" "$policy"; then
        echo "Leaving existing instructions intact in $policy"
    elif [ -f "$policy" ] && grep -Fq mac-queue "$policy"; then
        echo "Existing queue instructions in $policy. Merge $snippet manually." >&2
        exit 1
    else
        append=yes
    fi
fi
mkdir -p "$HOME/.local/bin"
if [ ! -e "$dest" ]; then
    (set -C; cat "bin/$tool" > "$dest")
    chmod 700 "$dest"
fi
[ -x "$dest" ] || { echo "$dest is not executable" >&2; exit 1; }
echo "Ready: $dest"
if [ "$append" = yes ]; then
    mkdir -p "$(dirname "$policy")"
    {
        printf '\n%s\n' "$marker"
        cat "$snippet"
        printf '%s\n' '<!-- end mac-queue -->'
    } >> "$policy"
    echo "Appended $snippet to $policy"
fi
