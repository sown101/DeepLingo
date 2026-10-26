# DeepLingo

DeepLingo turns trusted real content (YouTube videos with transcripts) into an
adaptive language-learning loop: content -> learning objects -> practice ->
assessment -> mastery -> review -> next session. The backend owns all pedagogy;
clients present it.

## Repository

| Path | What it is |
|---|---|
| `backend/` | FastAPI modular monolith, PostgreSQL/Supabase, Celery content worker, AI integration |
| `deeplingo_app/` | Flutter mobile client (active) |
| `deeplingo_web/` | React/TypeScript web client (active) |
| `mobile_app/` | Legacy Flutter app, read-only reference |
| `docs/architecture/` | Architecture, ADRs, domain model, data authority, database schema/ERD |
| `docs/runbooks/` | Operational procedures (content worker, qualification harness, Supabase, GCP deployment) |
| `docs/product/` | Product concepts and plans |

Start with [AGENTS.md](AGENTS.md) (engineering constitution), the
[product vision](docs/product/PRODUCT_VISION.md) and
[docs/architecture/ARCHITECTURE.md](docs/architecture/ARCHITECTURE.md). The development
cloud deployment is described in the [GCP runbook](docs/runbooks/gcp-staging.md).

## Backend at a glance

```
backend/app/
  main.py        bootstrap/ (api.py, worker.py, wiring/)   platform/   kernel/
  modules/{identity,content,learner,assessment,learning,review}/
    contracts.py  domain/  application/  infrastructure/  api/  [worker/]
backend/tests/<module>/      backend/scripts/<module>/
```

Boundaries are enforced by `backend/.importlinter` inside the test suite
([ADR-015](docs/architecture/adr/015-backend-module-structure.md)).

```bash
cd backend && venv/Scripts/python.exe -m pytest -q
```

Run the API with `uvicorn app.main:app`; run the content worker on Linux with
`celery -A app.bootstrap.worker worker --pool=prefork` (see
[content worker runbook](docs/runbooks/content-worker.md)).
