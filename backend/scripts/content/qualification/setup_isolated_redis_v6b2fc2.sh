#!/usr/bin/env bash
set -euo pipefail
task_redis_dir=$(mktemp -d /tmp/deeplingo-prefork-redis.XXXXXX)
cd "$task_redis_dir"
apt-get download redis-server redis-tools libatomic1 liblzf1 libjemalloc2
for task_deb in ./*.deb; do dpkg-deb -x "$task_deb" "$task_redis_dir/runtime"; done
LD_LIBRARY_PATH="$task_redis_dir/runtime/usr/lib/x86_64-linux-gnu" "$task_redis_dir/runtime/usr/bin/redis-server" --version
printf 'REDIS_BINARY=%s/runtime/usr/bin/redis-server\n' "$task_redis_dir"
