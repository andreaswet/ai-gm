#!/bin/sh
set -eu

export AIGM_DATA_DIR="${AIGM_DATA_DIR:-/data}"
startup_uid=$(id -u)
app_uid=$startup_uid
if [ "$startup_uid" -eq 0 ]; then
    app_uid=10001
fi

as_aigm() {
    exec setpriv --reuid=10001 --regid=10001 --clear-groups --no-new-privs -- "$@"
}

can_use_data_dir() {
    set -- sh -c '[ -d "$AIGM_DATA_DIR" ] && [ -r "$AIGM_DATA_DIR" ] && [ -w "$AIGM_DATA_DIR" ] && [ -x "$AIGM_DATA_DIR" ]'
    if [ "$startup_uid" -eq 0 ]; then
        (as_aigm "$@")
    else
        "$@"
    fi
}

if ! can_use_data_dir; then
    if [ "$startup_uid" -ne 0 ] || [ ! -d "$AIGM_DATA_DIR" ] || [ -L "$AIGM_DATA_DIR" ] ||
        ! chown --no-dereference 10001:10001 -- "$AIGM_DATA_DIR" || ! can_use_data_dir; then
        printf 'AI Game Master cannot write to %s as uid %s. Mount a writable volume or grant that user access.\n' \
            "$AIGM_DATA_DIR" "$app_uid" >&2
        exit 1
    fi
fi

if [ "$startup_uid" -eq 0 ]; then
    as_aigm "$@"
fi
exec "$@"
