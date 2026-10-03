# 6B-2E-R — Admission / Redis diagnosis and remaining live qualification

2026-10-01. **PASS WITH DEBT, development only `sqlcckgdfxyrepqawahn`.**
**B2-04 CLOSED; ADR-012 ACCEPTED for the scoped policy.** Prior B2-01/B2-02/A09
closures preserved. 6B-2F is recommended, NOT started. No database schema/RPC/grant
change, migration replay, endpoint replacement, queue split, policy weakening or
other-project mutation in this task. Corrective history stays `20261001053159`.

## A. Admission timeout root cause

Primary **F — environment/network issue**, with a separately proven producer
reliability defect. Do not describe this as a lost response after correct server
completion: the reproduced server eventually emitted 500. Intermittent Supabase
connect timeouts/TLS resets occurred during setup; the final admission response
projection failed with **httpx.ConnectError / Windows errno 11001, getaddrinfo failed**,
from `LearnerLibraryService._detail -> VideoTranscriptRepository.list_for_video`.
DNS/provider/network instability's underlying infrastructure cause is not established.
No environment proxy was configured; both trust_env health GET probes returned 200.

The historical cap harness SUPPRESSED broker publish, so its original timeout
cannot truthfully be attributed to Redis. This round's actual unsuppressed request
did reproduce a post-commit timeout with measured stage timings below. There was
no evidence of database lock deadlock, invalid Redis credentials, TLS-policy drift
or mixed broker configuration. Network recovery was observed, not attributed to a
manual DNS repair. Persistent immunity to network failures is NOT certified.

## B. PostgreSQL committed before client timeout — YES

[Redacted timing and independent DB observation](admission-timing-v6b2er.json).
Times are UTC, 2026-10-01; local Asia/Saigon is UTC+07:00.

| Boundary | UTC timestamp | Result |
|---|---|---|
| Client POST / server receive | 07:33:12 | Actual authenticated Library admission |
| Auth returns | 07:33:19.081676 | Verified principal, no bypass |
| Authorized admission / RPC starts | 07:33:26.770892 | Existing service-only RPC |
| RPC returns | 07:33:29.330979 | 2.560s, accepted durable intent |
| Immediate publish starts | 07:33:30.366601 | Non-authoritative post-commit dispatch |
| Publish returns | 07:33:43.859789 | 13.493s, actual Redis publication |
| Dispatch-metadata write errors | 07:33:52.407694 | 8.547s, ConnectError; caught |
| Client times out | 07:33:52.719880 | 40.471s total |
| Server response starts | 07:33:53.065016 | 500 after transcript-projection DNS failure |
| Independent DB read | 07:33:54.924829 | Exactly one durable intent and membership |

Intent `3feb14c0-5d19-4c81-82c4-306457e6e9fa`, Video
`61d8d370-836c-4980-9bc0-9dec6f76ed6c`, generation1, epoch0, pending survived.
This is not proof that PostgreSQL alone or Redis alone consumed the entire 40s.
An earlier Auth create also committed despite lost receipt; it was found through
independent hosted inventory and the SAME test user reconciled, not blindly recreated.

## C. Redis DNS/TCP/TLS/auth

Same intended endpoint: `redis-12876.c1.ap-southeast-1-1.ec2.cloud.redislabs.com:12876`,
scheme **redis://**, TLS not configured/required by this URL. Credentials omitted.
Fingerprint `a4b1defbdafbde686d5fe876dcd1efa6fb9dffb6404f06c8fded7e9ef80aa4fe`
matches earlier development qualification, `.env`, Celery and all four role probes.
No shell override or API/Worker/Beat/harness drift; no Redis instance was created.

Layered initial results: DNS -> `54.179.161.166` (0.944s), TCP PASS (1.189s),
authenticated Redis PING TimeoutError (5.010s). Later same-endpoint tracing:
AUTH response PASS (1.243s), two CLIENT setup responses PASS, PING PASS (0.195s).
No wrong-password response. An optional TLS handshake to this plain endpoint timed
out; this is not proof that TLS is supported or required, and no TLS fallback/switch
was implemented. Unauthenticated raw PING timed out and does not invalidate the
subsequent authenticated result. Each layer is reported independently.

[Configuration/layers](broker-diagnosis-v6b2er.json),
[handshake](redis-handshake-v6b2er.json), [HTTP/proxy checks](http-network-v6b2er.json).

## D. Celery producer timing and policy

Installed Celery5.4.0 / Kombu5.6.2 / Redis5.2.0. Before fix: broker_connection_timeout4,
connection retry true/max100, startup retry inherited/null; publish retry true/max3;
empty transport options; Redis socket/connect timeout defaults **None**. A read-only
`ensure_connection(max_retries=0, timeout=6)` did not return within the external
observation window and its owned process was stopped. Kombu retry-loop deadline
does not interrupt an in-flight Redis socket read. Actual publish above took 13.493s.
The installed sources were inspected; [Celery calling documentation](https://docs.celeryq.dev/en/stable/userguide/calling.html#message-sending-retry)
also distinguishes publication retry from execution retry.

## E. Infrastructure versus product defect

Infrastructure was intermittent DNS/TLS/protocol availability, including errors
OUTSIDE the producer. Independently, synchronous best-effort publication lacked
Redis I/O bounds and could hold an already-accepted request waiting on transport.
That producer defect warranted the small authorized fix. It did not justify changing
durable acceptance, schema, budgets, cap, claim fencing or CAS.
The fix is NOT a complete end-to-end HTTP/DNS/DB deadline or a repair of the
post-admission transcript-read failure. That response-projection/network resilience
remains explicit operational/product debt; no speculative payload/availability
fallback was introduced to hide it.

## F. Code/config fix

Only production changes in this round:

- `app/core/config.py`: positive finite bounded
  CONTENT_PUBLISH_CONNECT_TIMEOUT_SECONDS and CONTENT_PUBLISH_SOCKET_TIMEOUT_SECONDS,
  both default2s, maximum10s.
- `app/services/content/dispatcher.py`: dedicated producer connection with those
  socket/connect bounds, transport max_retries0/retry_on_timeoutFalse and per-send
  retryFalse. No unbounded shared producer-pool acquisition. Existing transport
  options preserved. Worker/Beat global connection/startup policy is unchanged.

These are **per-I/O bounds**, not one fixed total HTTP/DNS deadline. Multiple healthy
Redis operations can sum; DNS and database reads have separate behavior. No thread
timeout leaving a runaway publish, new subsystem, dependency, endpoint, queue,
task-execution policy, confidence threshold or authority field was introduced.

## G. Broker-unavailable admission

13 new focused tests include deterministic actual local TCP blackhole through the
real Celery/Kombu producer, using .05s test-only I/O bounds: HTTP202 within a <2s
test bound, exactly one retained intent/Library/Video, same resource reuse, then
reconciler delivers the SAME intent. This is quota-free unit persistence, NOT hosted
PostgreSQL proof or a replacement development Redis. Two stage adapters/options,
connection cleanup, unchanged consumer settings and invalid timeout values covered.

Hosted cap admissions intentionally lost immediate publications but returned202
after real RPC commits; audit contains the corresponding durable rows. Real
Worker/Beat retry publication-loss proof used a scoped single publisher failure,
not shutdown of shared Redis. Later automatic delivery completed the same intent.
All of these evidence tiers are distinguished below.

## H. Remaining live gates — PASS

First, real same-broker recovery probe PASS: one threads worker, queue celery,
concurrency2, prefetch_count2/multiplier1, actual inspect active/reserved/scheduled[];
one real 60s Beat tick executed by worker, PING before/after PASS. Owned probe
processes stopped. [Service recovery](services-connectivity-v6b2er.json).

Then ONLY remaining gates resumed. Prior hosted security and durable
Worker/Beat-restart proof referenced unchanged; no migration/security replay.
Real API/JWT/hosted PostgreSQL/Redis/worker/Beat with manifest
**09da69758f502180**, deterministic source/provider ports, unchanged backoffs.
[Full redacted live audit/events](content-retry-remaining-live-v6b2er.json).

| Gate | Exact observed durable result |
|---|---|
| Last-slot concurrency | 49 active; independent barrier-synchronized APIA/APIB RPCs: cap49 HTTP202, cap50 HTTP503/content_backlog_full; active exactly50, loser membership/intent0 |
| Reuse / capacity release | Existing resource reused at50; current-token terminal cap0 failure freed slot; formerly rejected Video then accepted |
| Transient preparation | intent741f7395-7afb-4e42-a660-4504aeba9700, generation1 epoch1->2, completed |
| Duplicate before due | Actual duplicate Redis receipt returned not_claimed; epoch1, generation and next_retry_at unchanged |
| Transcript exhaustion | dddead1f-f957-4c44-bde8-05891fcc6aaa, generation1, exactly4 claims, failed |
| Preparation exhaustion | 0982010a-4a77-412a-96cd-9fd1355894af, generation1, exactly3 claims, failed |
| Beat budget / no resurrection | Multiple new transport task IDs reused the same intent/generation; an extra real Beat tick left all terminal rows byte-equivalent |
| Permanent / unknown | dc6687a9... permanent validation_failed and 6dcdf347... unknown_failure terminal at epoch1 |
| Malformed output | Strict model rejected invalid candidates array; preparation8cd9e9af... permanent validation_failed, epoch1, no retry loop |
| Explicit retry / isolation | Owner created transcript generation2/new UUID for exhausted and unknown jobs; old failed rows unchanged; wrong owner404, permanent retry409 |
| Poison / healthy | Healthy completed both stages before transcript poison exhaustion; worker capacity progressed on one queue |
| Retry publish loss | 011b2474-a45d-49b3-b6d8-513b369013ed retained PostgreSQL pending/due state after one lost publication; later Beat completed epoch2/gen1 |
| Death during retry | 64d69a53-e817-4509-8621-65e45fa59c08: epoch1 transient, epoch2 committed then owned worker killed, natural short-proof lease expiry/Beat recovery, epoch3/gen1 completed, recovery_count1; stale owner write rejected |
| Actual topology | Single celery queue, threads pool concurrency2, multiplier1; no hard-time-limit qualification claimed |
| Metadata / persistence | 70 unique audited intents incl. cap fixtures; duplicate ID/stage-generation0; allowlisted failure class/code only; old failed history unchanged; one LO per successful case |

[Duplicate-before-due proof](content-retry-not-due-v6b2e.json),
[independent offline evidence consistency audit](retry-evidence-audit-v6b2er.json).
Raw exception/provider bodies were not persisted as intent failure metadata.
Reviewed SQL nulls raw Video processing_error; no direct error-body writer introduced.
Not an external AI/model qualification, exactly-once billing or combined 2F certificate.

## I. Final cleanup, persistence and fresh regression

All DB/Auth cleanup is manifest-owned. Exclusive Concept deleted only after zero
references; shared content retained. Independent hosted check: fixture Videos0,
Auth users0, all work intents0; shared six full-row fingerprints match preflight;
historical Attempts/Assessments/Applications/ReviewStates/ReviewEvents remain4 each.
[Final DB/regression evidence](final-cleanup-v6b2er.json).

The diagnostic's ONE queued deleted-fixture receipt was removed by exact serialized
message comparison (`LREM`1); no unrelated write or key/queue purge. Final remaining
run required no removals: test queued0/unacked0, total queued0, PING/inspection worked.
[Diagnostic receipt cleanup](admission-broker-cleanup-v6b2er.json),
[remaining final broker cleanup](remaining-broker-cleanup-v6b2er.json).
After stopping owned workers, active/reserved lists are not directly observable
from stopped processes; OS inventory confirms no Python proof processes remain.
During service recovery, these inspect lists were explicitly empty. No unrelated
process/service was killed. Temporary runtime logs/manifests stay outside source.

AFTER final live cleanup:

- New publisher + admission + 2E + 2B/2C/2D + authority/security: **245 passed,
  16 warnings, 7.97s**.
- Full backend: **1311 passed, 6 skipped, 16 warnings, 16.81s**.
- Existing warnings: pytest-asyncio loop scope; Pydantic/gotrue/FastAPI deprecations.
  Skips do not stand in for live proof. No frontend production change.

Supabase skills influenced layer-by-layer verification, narrow role review and
manifest-only cleanup. No advisory ad-hoc schema iteration was used.

## J. Closure and remaining debt

**B2-04 CLOSED on authorized development only. ADR-012 ACCEPTED for scoped policy.**
B2-01/B2-02/A09 remain CLOSED there, not staging/production. All prescribed scoped
live gates now pass; do not infer public-release or infrastructure uptime guarantees.

Debt: combined fault/side-effect matrix, qualified hard-limit process pool/topology,
fairness/pressure measurements (6B-2F); intermittent DNS/TLS operations and complete
HTTP/DB deadline/response-projection resilience; broader synchronous content B2-03;
existing warnings, dormant legacy tasks and scaling-triggered queue/cap tuning.

Recommend **6B-2F — Async Reliability Fault-Injection Certification**.
**NOT STARTED.** No further phase or infrastructure replacement is authorized here.
