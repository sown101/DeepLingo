#!/usr/bin/env bash
# M2.3a: disposable PostgreSQL 16 + psycopg2 for the AI cost ledger harness (verify_ledger_pg_m2_3a.py).
# Run inside WSL Ubuntu 24.04. Ubuntu packages are downloaded and EXTRACTED into a task directory: no apt install,
# no root, no hosted URL, no credentials. The cluster listens on a private UNIX socket only (no TCP).
#
#   bash ledger_pg_runtime_m2_3a.sh start          -> prints TASK_DIRECTORY=/tmp/deeplingo-m23a-pg.XXXXXX
#   bash ledger_pg_runtime_m2_3a.sh stop <dir>     -> stops the cluster and removes exactly that directory
set -euo pipefail
port=55433
case "${1:-}" in
  start)
    [[ $# == 1 ]]
    task_dir=$(mktemp -d /tmp/deeplingo-m23a-pg.XXXXXX)
    printf 'TASK_DIRECTORY=%s\n' "$task_dir"
    cd "$task_dir"
    apt-get download postgresql-16 postgresql-client-16 libpq5 python3-psycopg2
    for deb in ./*.deb; do dpkg-deb -x "$deb" "$task_dir/runtime"; done
    export LD_LIBRARY_PATH="$task_dir/runtime/usr/lib/x86_64-linux-gnu"
    bin="$task_dir/runtime/usr/lib/postgresql/16/bin"
    "$bin/initdb" -D "$task_dir/cluster" -L "$task_dir/runtime/usr/share/postgresql/16" -U postgres \
      --auth=trust --no-locale >/dev/null
    mkdir "$task_dir/socket"
    "$bin/pg_ctl" -D "$task_dir/cluster" -l "$task_dir/postgres.log" \
      -o "-h '' -k $task_dir/socket -p $port" -w start >/dev/null
    "$bin/psql" -h "$task_dir/socket" -p "$port" -U postgres -d postgres -v ON_ERROR_STOP=1 -Atc 'select version();'
    PYTHONPATH="$task_dir/runtime/usr/lib/python3/dist-packages" python3 -I -c \
      'import sys; sys.path.insert(0, sys.argv[1]); import psycopg2; print("psycopg2", psycopg2.__version__)' \
      "$task_dir/runtime/usr/lib/python3/dist-packages"
    printf 'RUNTIME_READY=%s\n' "$task_dir"
    ;;
  stop)
    [[ $# == 2 ]]
    task_dir="$2"
    # Only the exact task-owned disposable directory; never workspace or shared data.
    [[ "$task_dir" =~ ^/tmp/deeplingo-m23a-pg\.[A-Za-z0-9]{6}$ ]]
    [[ "$(realpath "$task_dir")" == "$task_dir" ]]
    [[ -O "$task_dir/cluster/postmaster.pid" ]]
    export LD_LIBRARY_PATH="$task_dir/runtime/usr/lib/x86_64-linux-gnu"
    "$task_dir/runtime/usr/lib/postgresql/16/bin/pg_ctl" -D "$task_dir/cluster" -m fast -w stop >/dev/null
    rm -rf -- "$task_dir"
    [[ ! -e "$task_dir" ]]
    printf 'TASK_RUNTIME_REMOVED=%s\n' "$task_dir"
    ;;
  *)
    echo "usage: $0 start | stop /tmp/deeplingo-m23a-pg.XXXXXX" >&2
    exit 2
    ;;
esac
