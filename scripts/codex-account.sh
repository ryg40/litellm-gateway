#!/bin/sh
# Use the same checks, lock and confirmation as switch-codex-order.py.
set -eu

case "${1:-}" in
    status)
        shift
        set -- --status "$@"
        ;;
    activate|deactivate)
        action=$1
        shift
        if [ "$#" -eq 0 ]; then
            printf '%s\n' "Give an account: codex1, codex2 or codex3." >&2
            exit 2
        fi
        account=$1
        shift
        case "$account" in 1|2|3) account="codex$account" ;; esac
        set -- "--$action=$account" "$@"
        ;;
    -h|--help|"")
        printf '%s\n' "Usage: $0 status" \
            "       $0 {activate|deactivate} {1|2|3|codex1|codex2|codex3} [--dry-run|--yes]" \
            "Changes codex-auto routing only. Prompts for confirmation unless you pass --yes."
        exit 0
        ;;
    *)
        printf 'Unknown action: %s. Use --help.\n' "$1" >&2
        exit 2
        ;;
esac

exec python3 "$(dirname "$0")/switch-codex-order.py" "$@"
