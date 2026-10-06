# C3 certification runtime runbook

Local-only infrastructure, not a deployment manager. See [A–AG report](https://github.com/sown101/DeepLingo/blob/12eeee3/backend/docs/architecture/backend/runtime-stabilization-report-v6b2fc3.md).

1. Use the already-qualified persistent Linux environment. Start a new exclusive isolated PostgreSQL helper using `scripts/content/qualification/isolated_pg_runtime_v6b2e_corrective.sh`. Record its exact cluster/PID for cleanup. Do not use hosted URLs for local proof.
2. Run Windows `venv/Scripts/python.exe -m scripts.content.qualification.launch_runtime_wsl_v6b2fc3 --help` for exact arguments. `--local-only` is mandatory; supply the task-owned PG runtime and extracted Redis binary. It cannot run hosted qualification.
3. Keep `.qualification_runs/<UUID>/manifest.json`, append-only `journal.jsonl` and separate stdout/stderr private. Never attach credentials, raw provider responses or claim tokens to public evidence.
4. Controller crash does not mean business failure. Resume controller only after actual DB/Redis/actor observation. A PASS journal line alone grants nothing. Torn records and unavailable infrastructure invalidate the affected evidence.
5. Cleanup reads owned-resource ledger and validates boot/start ticks. Never `pkill`, WSL shutdown, broad process termination or Redis purge. Stop the exact separately created PG helper with its own verified pg_ctl; retain diagnostics if needed.
6. For a future authorized development inspection only: Linux `python -m scripts.content.qualification.qualify_hosted_prefork_v6b2f --inspect-resume <exact-private-run-directory>`. This does not resume execution or repair state. Old hosted run fixtures were already cleaned; create fresh manifest-owned fixtures only with authorization.

Windows outer logs survive WSL exit; Linux monitor records actual child exit when it can waitpid. Whole-VM death leaves child exit UNKNOWN, never inferred from launcher exit1. Monitors do not restart services. A planned signal may be handled and return 0 (Beat); record injection and actual exit separately.

Bounds: 10 MiB journal, 1 MiB per log stream, byte-drop count recorded. Logs are chunk-redacted defense-in-depth; child commands and business logs must avoid credentials/raw sensitive payloads from inception. No universal arbitrary-secret redaction claim.

Before any remaining hosted run, revalidate development principal/environment, Redis and worker topology; preserve valid historical scoped evidence. Select remaining gates explicitly. Never invoke the original full matrix merely because the runtime is locally ready.
