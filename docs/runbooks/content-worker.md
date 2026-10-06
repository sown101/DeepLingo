# Supported Content worker runtime — 6B-2F-C2

Owner decision2026-10-01: **SUPPORTED CONTENT WORKER: Linux + Celery prefork**.
Direction is final; qualification scope/evidence must still be read separately.
**Windows-native thread pool: UNQUALIFIED DEVELOPMENT CONVENIENCE / NOT RELIABILITY QUALIFIED.**
Windows remains usable for API development/unit tests. Do not restore threads/solo
as a second production-supported topology or claim that configured limits work there.

## Canonical startup

Working directory: backend root; use the backend Linux environment/dependencies.
No hosted topology rollout is authorized by this document.

```bash
python -m scripts.content.run_content_worker
# Equivalent explicit invocation:
celery -A app.bootstrap.worker:celery_app worker --pool=prefork --concurrency=2 --prefetch-multiplier=1 --queues=celery --loglevel=INFO
# Separate process, not embedded worker Beat:
celery -A app.bootstrap.worker:celery_app beat --loglevel=INFO
```

The launcher rejects non-Linux. Production soft1500/hard1800 and lease2100 remain
in existing task/config sources; no duplicate CLI deadline defaults. Concurrency2,
prefetch multiplier1, single celery queue, early ACK unchanged. PostgreSQL owns
intent/retry/claim fencing/CAS. Redis is transport, not recovery authority.
Celery/billiard parent supervises hard-killed child replacement; an external service
supervisor for parent/Beat crash remains deployment operations work, not implemented
by this task. Local proof must show the parent survives repeated child kills.

## Resource inventory / lifecycle boundary

| Resource reachable by active Content tasks | Classification | Ownership / correction |
| --- | --- | --- |
| Settings, Celery task definitions, JSON DTO/type constants | SAFE PRE-FORK | Configuration/registrations, no authoritative in-memory learner state |
| Supabase anon/service wrappers and imported aliases | STATELESS / IMMATERIAL at import; concrete client POST-FORK REQUIRED | PID cache + stable proxy; factory not called at import; child resets inherited ownership/mutex |
| Supabase auth/session and PostgREST HTTP connection pools | POST-FORK REQUIRED | Real SDK created on first child use; repositories created per task; child reuses PID-owned client |
| Concrete schema/request builders returned by SDK | POST-FORK REQUIRED | Obtained within task/repository operation; never global cached service/repository |
| Repositories, claim adapters, Content factories | STATELESS / IMMATERIAL before task | Factory constructs claim-scoped repositories/services inside task using current client proxy |
| OpenAI-compatible extraction/enrichment clients/httpx | POST-FORK REQUIRED | Factories instantiate per task, not module scope; unchanged strict schemas/provider ports/timeout policy; normal vendor object lifecycle/process teardown |
| YouTubeService/source wrapper | STATELESS / IMMATERIAL | Constructed per task; requests/vendor fetch invoked only during execution; no module-owned connected HTTP client |
| Transcript normalizer / language/reference dictionaries | SAFE PRE-FORK | Pure/read-only data; per-call mutation local |
| Optional Cutlet/native tokenizer | POST-FORK REQUIRED | Previously created at import; now PID-owned lazy engine; no unrelated tokenizer/toolchain installation |
| Optional pypinyin module tables / pure romanization metadata | SAFE PRE-FORK | No live network/socket/session; existing optional capability unchanged |
| Celery/Kombu Redis producer pools | POST-FORK REQUIRED by vendor lifecycle | Celery manages process pool/connection cleanup; bounded explicit producer connection inside task; no manually shared Redis instance in active worker |
| Application cache mutex | POST-FORK REQUIRED | register_at_fork replaces inherited lock; PID transition also resets; mutex held at parent fork covered by real Linux test |
| Event loops / thread-local harness clients | STATELESS / IMMATERIAL to active V3 production | Active V3 synchronous, no global event loop or thread-local requirement. Legacy own-loop tasks and old proof thread-local patches are not active V3 runtime design |
| Legacy imported task modules / grammar metadata cache | SAFE PRE-FORK for definitions/plain metadata only | Network clients instantiated inside dormant legacy tasks, not module import; legacy work is not newly certified |

`ProcessClientProxy` preserves existing import names but is not a `None` sentinel:
unconfigured operations fail closed with a safe configuration error; bool/is_connected
resolve availability. No SQL/service-role credentials reach clients/logs.
No module-global repository/service was found capturing a concrete pre-fork network
client in the active task factories. Holding a concrete SDK request across fork is
not supported; factories must remain inside tasks. Child shutdown closes already
initialized Supabase PostgREST/auth resources; SIGKILL relies on OS teardown.
No new domain infrastructure dependency introduced (cache lives in app/db).

## Reproducible local WSL qualification

No Docker required. Ubuntu Linux/Python3.12.3, Celery5.4.0 pinned in requirements.
Qualification venv uses the existing requirements source, not an alternate backend
dependency list. Other dependencies remain historically unpinned; record resolved
versions with evidence rather than claiming complete lockfile reproducibility.

```powershell
# Only if Ubuntu ensurepip is absent (owner-authorized minimum prerequisite):
wsl -d Ubuntu -u root -- sh -lc 'apt-get update && apt-get install -y python3.12-venv'
wsl -d Ubuntu -- bash /mnt/d/DeepLingo/backend/scripts/content/qualification/setup_prefork_wsl_v6b2fc2.sh --local-only
wsl -d Ubuntu -- bash /mnt/d/DeepLingo/backend/scripts/content/qualification/isolated_pg_runtime_v6b2e_corrective.sh
wsl -d Ubuntu -- bash /mnt/d/DeepLingo/backend/scripts/content/qualification/setup_isolated_redis_v6b2fc2.sh
```

Use exact emitted PG runtime and Redis binary paths, never hosted URLs or a broad
glob for cleanup. Example run from WSL, replace paths with this run's emitted values:

```bash
cd /mnt/d/DeepLingo/backend
/var/tmp/deeplingo-prefork-v6b2fc2-env/bin/python -m scripts.content.qualification.qualify_prefork_v6b2fc2 --local-only --pg-runtime /tmp/deeplingo-2ec-pg.bPX9gE --redis-binary /tmp/deeplingo-prefork-redis.YgoI6w/runtime/usr/bin/redis-server --output docs/architecture/backend/prefork-local-live-v6b2fc2.json
```

Harness overrides environment BEFORE app imports: ENVIRONMENT=test, Redis127.0.0.1
exclusive port, Supabase URL127.0.0.1 exclusive port, fixture-only dummy credentials,
proof lease flag, lease15. It does not use hosted broker or Supabase credentials.
Worker/producer tasks both soft5/hard10, soft signal deliberately ignored only by
fixture hanging work; Beat2s proof-only. Order5<10<15; production1500/1800/2100 and
Beat60 unchanged. Real automatic DB retry delays60/120/240 are NOT accelerated.

Isolated local PG uses the existing representative fixture plus unchanged existing
claim/recovery/failure/terminal RPC SQL; no new migration file/deployed RPC edit.
Loopback REST fixture bridge exercises real Supabase/PostgREST/httpx clients under
service role. This is not a real Supabase Auth/PostgREST deployment, hosted RLS proof
or full content semantic generation proof. Deterministic services avoid vendor AI,
but real production Content task/repository/dispatcher/claim/recovery execute.

## Local gates before hosted readiness

- P0 actual prefork parent/two children, safe SDK/PG access and Content completion.
- P1 healthy second slot; actual hard-killed child disappears/replacement runs.
- P2 transcript + preparation children both hang; real Beat receipt reserved;
  both killed, parent survives, new capacity executes reconciler; natural DB
  lease/backoff creates new epoch/token under same intent/generation, terminal.
- Repeated hangs reach transcript4/preparation3 claims, finite terminal failure;
  additional real Beat cycles cannot resurrect, later healthy work completes.
- Real Linux fork tests: parent not reused, same-child reuse, independent children,
  inherited locked mutex safely replaced; alias/repository PID tests.
- Focused/full backend regression; cleanup only owned processes/private cluster.

Record failures too. Initial Redis packaging missed libatomic/liblzf/libjemalloc;
ldd used to identify complete runtime libraries. Initial proof guard incorrectly
rejected Ubuntu redis-server symlink; corrected only guard. Next proof producer
headers still encoded production limits; corrected proof-only producer and worker
overrides. Neither attempt is hard-timeout PASS; artifacts retained separately.

## Setup follow-up

FastAPI pinned to established backend0.115.0: initial resolution0.142.2 broke
seven route-inspection tests, not worker isolation. No test softened. WSL dropped
the /tmp venv on subsystem restart after cleanup; setup now uses /var/tmp.
Private proof clusters/brokers remain disposable /tmp. Resolved versions are in
the independent audit; this is not a full dependency lockfile.

## Hosted qualification plan — NOT authorized here

After local PASS and owner authorization: verify sqlcckgdfxyrepqawahn development,
same current source/versions and actual Linux-prefork topology; inspect no mixed
old/new workers and clean owned queue state. No schema migration. Use manifest-owned
exclusive learners/content, actual deterministic source/provider ports and current
production repositories/RPCs. Run P0/P1/P2, stale/duplicate guard, both stages,
repeated-hang4/3 and healthy-after-kills with guarded short limits. Record actual
PIDs/deaths/replacements, raw persistence redacted, ACK/epoch/token fingerprints,
Beat receipt execution and final fixture state. No manual reset/enqueue/restart as
recovery, no shared queue purge. Cleanup owned fixtures/receipts/actors only;
independent DB/Auth/Redis0 and shared fingerprints unchanged, fresh regressions.
B2-05 stays OPEN until hosted gates pass; then resume remaining original6B-2F matrix.
