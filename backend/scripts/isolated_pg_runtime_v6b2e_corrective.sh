#!/usr/bin/env bash
# Disposable Ubuntu binaries/cluster only: no apt install, hosted URL or credentials.
set -euo pipefail
if [[ "${1:-}" == stop ]]; then
  task_pg_dir="${2:-}"
  [[ "$task_pg_dir" =~ ^/tmp/deeplingo-2ec-pg\.[A-Za-z0-9]{6}$ ]]
  [[ "$(realpath "$task_pg_dir")" == "$task_pg_dir" ]]
  [[ -O "$task_pg_dir/cluster/postmaster.pid" ]]
  export LD_LIBRARY_PATH="$task_pg_dir/runtime/usr/lib/x86_64-linux-gnu"
  "$task_pg_dir/runtime/usr/lib/postgresql/16/bin/pg_ctl" -D "$task_pg_dir/cluster" -m fast -w stop
  # Validated exact task-owned disposable directory; never workspace/shared data.
  rm -rf -- "$task_pg_dir"
  [[ ! -e "$task_pg_dir" ]]
  printf 'TASK_RUNTIME_REMOVED=%s\n' "$task_pg_dir"
  exit 0
fi
[[ $# == 0 ]]
task_pg_dir=$(mktemp -d /tmp/deeplingo-2ec-pg.XXXXXX)
printf 'TASK_DIRECTORY=%s\n' "$task_pg_dir"
cd "$task_pg_dir"
apt-get download postgresql-16 postgresql-client-16 libpq5
for task_deb in ./*.deb; do
  dpkg-deb -x "$task_deb" "$task_pg_dir/runtime"
done
export LD_LIBRARY_PATH="$task_pg_dir/runtime/usr/lib/x86_64-linux-gnu"
task_pg_bin="$task_pg_dir/runtime/usr/lib/postgresql/16/bin"
ldd "$task_pg_bin/postgres"
"$task_pg_bin/initdb" -D "$task_pg_dir/cluster" -L "$task_pg_dir/runtime/usr/share/postgresql/16" --auth=trust --no-locale
mkdir "$task_pg_dir/socket"
# Private UNIX socket only; do not expose TCP or touch existing services.
"$task_pg_bin/pg_ctl" -D "$task_pg_dir/cluster" -l "$task_pg_dir/postgres.log" -o "-h '' -k $task_pg_dir/socket -p 55432" -w start
"$task_pg_bin/psql" -h "$task_pg_dir/socket" -p 55432 -d postgres -v ON_ERROR_STOP=1 -c 'select version();'
printf 'RUNTIME_READY=%s\n' "$task_pg_dir"
