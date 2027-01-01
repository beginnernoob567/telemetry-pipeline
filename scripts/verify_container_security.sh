
#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
    echo "Usage: $0 <service> <image>" >&2
    exit 1
fi

SERVICE="$1"
IMAGE="$2"

case "$SERVICE" in
    simulator|consumer|dashboard)
        EXPECTED_UID=10001
        EXPECTED_GID=10001
        APP_FILE=main.py
        CHECK_HOME=true
        ;;
    db-migrate)
        EXPECTED_UID=non-root
        EXPECTED_GID=non-root
        APP_FILE=alembic.ini
        CHECK_HOME=false
        ;;
    *)
        echo "Unsupported service: $SERVICE" >&2
        exit 1
        ;;
esac

echo "===== Security verification: $SERVICE ====="
echo "Image: $IMAGE"

docker run --rm --entrypoint sh "$IMAGE" -ec '
    expected_uid="$1"
    expected_gid="$2"
    app_file="$3"
    check_home="$4"

    test "$(id -u)" -ne 0
    echo "PASS: Runtime UID is non-root"

    test "$(id -g)" -ne 0
    echo "PASS: Runtime GID is non-root"

    if [ "$expected_uid" != "non-root" ]; then
        test "$(id -u)" -eq "$expected_uid"
        test "$(id -g)" -eq "$expected_gid"
        echo "PASS: Expected UID and GID"
    fi

    test -f "$app_file"
    test -r "$app_file"
    echo "PASS: Application file exists and is readable"

    test ! -w "$app_file"
    echo "PASS: Application file is not writable"

    test ! -w .
    echo "PASS: Application directory is not writable"

    if [ "$check_home" = "true" ]; then
        test "$HOME" = /home/app
        test -d "$HOME"
        touch "$HOME/permission-test"
        rm "$HOME/permission-test"
        echo "PASS: Home directory is writable"
    fi

    touch /tmp/permission-test
    rm /tmp/permission-test
    echo "PASS: Temporary directory is writable"

' sh "$EXPECTED_UID" "$EXPECTED_GID" "$APP_FILE" "$CHECK_HOME"

echo "PASS: All security checks completed for $SERVICE"
