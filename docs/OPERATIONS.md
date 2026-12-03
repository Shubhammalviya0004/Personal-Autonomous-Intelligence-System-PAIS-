# Operations and troubleshooting

## Runtime

`python scripts/configure.py` creates `.env` with fresh secrets and preserves existing configuration. Add the DeepSeek key locally. Production requires HTTPS and a strong explicit signing secret. Use one Uvicorn worker and one application owner per storage directory.

SQLite is authoritative; checkpoints live separately under `PAIS_STORAGE_DIR`. PostgreSQL can use `postgresql+psycopg://...` after installing `psycopg[binary]`; migrations use portable SQLAlchemy types. PostgreSQL live verification and distributed checkpoints/scheduler coordination remain separate work.

For semantic memory, install `requirements-memory.txt`, prefer CPU PyTorch and pre-download the model. A Compose image must be extended to include those dependencies and a writable persistent model cache. Neo4j runs under the `graph` profile after its password is set. Reconciliation rebuilds derived indices from SQL. The default container backend has no Docker control socket; native backend + Docker is the initial supported execution setup. Sandbox jobs cannot download packages/datasets; add approved dependencies at image-build time.

## Backup and restore

Stop the backend, then:

```powershell
.\.venv\Scripts\python.exe scripts/backup.py backups/pais-2026-11-28
```

The script acquires the app lease, uses SQLite's backup API for both databases, and copies artifacts, workspaces and the generated signing secret. It refuses an existing destination or one inside runtime directories. Treat backups as sensitive. Explicit `.env` secrets require separate secret-manager backup.

Restore with the application stopped. Preserve existing runtime data before copying into an empty target. Restore `pais.db` to `PAIS_DATABASE_URL`, `checkpoints.db` and artifacts under storage, and `workspace/` under the workspace root. Restore signing configuration to retain sessions, or rotate it to invalidate them. Start to apply migrations and queue memory reconciliation. Do not mix databases from different backup times. PostgreSQL requires its own `pg_dump` recovery procedure.

## Checks

`python -m pytest -q` uses injected provider/HTTP fixtures. `PAIS_TEST_DOCKER=1` enables actual container checks. `python scripts/check_sources.py` saves real scholarly responses. `npm run build` builds React; `npm exec playwright test` checks installed Edge on Windows. For Linux change the test browser channel and Python executable. `python scripts/export_openapi.py` exports API schemas.

## Troubleshooting

| Symptom | Action |
|---|---|
| Default Python is 3.14 | Use explicit Python 3.11–3.13. |
| pip says no available versions without fetching | Check `PIP_NO_INDEX`; this environment needed approved `pip --isolated install --index-url https://pypi.org/simple ...`. |
| npm `ENOTCACHED` | Check forced offline settings; use approved `npm ci --offline=false --prefer-online`. |
| Vite `spawn EPERM` | Permit the local compiler subprocess. |
| Key configuration error | Set `PAIS_DEEPSEEK_API_KEY` in root `.env` and restart. |
| A short request exhausts budget | Accounting conservatively includes tool schemas and UTF-8 bytes. Shorten context or deliberately adjust server allocation. |
| Generation pauses | Review Agent activity for an exact-argument approval. |
| Backend lease fails | On Windows use `scripts/dev.ps1 backend`; it reuses a healthy PAIS server on port 8001. For a manual Uvicorn restart, stop the previous backend first. Startup retries the storage lock for five seconds; a backend or backup still using it must finish before another can start. |
| Login or registration says `Not Found` | Start PAIS with `scripts/dev.ps1 backend` (Windows) or `scripts/dev.sh backend` (Linux). The native API uses port 8001; Vite must proxy to PAIS rather than another app on port 8000. |
| SQLite locked | Check duplicate owners; never copy live WAL files manually. |
| Graph/semantic unavailable | Check adapter config, dependencies, model cache and sync backlog, then reconcile. |
| Docker pipe unavailable | Start Docker Desktop's Linux engine and wait for `docker info`. |
| Docker export EOF / engine HTTP 500 | Inspect Docker diagnostics, resources and disk. Retry after engine recovery; do not call the failed build a passed test. |
| PDF fails | Check sandbox image/daemon, 200 KB / 100-page limits and encryption. No OCR. |
| Task interrupted after restart | Inspect recorded effects before submitting a new idempotency key. |
| Refresh fails behind proxy | Check HTTPS, cookie path, allowlisted origin and CSRF header. |

## Production gate

Complete live DeepSeek acceptance tests, real sandbox isolation/artifact/cancellation tests, actual Chroma/model and Neo4j integration tests, Linux Compose smoke checks, backup/restore drills and security review. Freeze dependencies per platform, pin image digests, configure TLS/secrets, test realistic load and address `IMPLEMENTATION_STATUS.md`. Builds and fixture tests alone do not establish production readiness.
