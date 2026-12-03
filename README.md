# PAIS · Personal Autonomous Intelligence System

A local-first AI workspace with authenticated conversations, persistent LangGraph execution, scoped memory, scholarly research, approved software changes, and Docker-isolated experiments.

**This is a working initial implementation with verified local functionality and tracked gaps, not a certified production-ready release.** See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) for acceptance tests and remaining work. No model-weight training or consciousness is implemented or claimed.

## Windows 11 setup

Use Python **3.11–3.13**, Node.js 22+, and Git. Python 3.14 is excluded until optional ML dependencies have been validated. From this directory:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe scripts/configure.py
```

Edit the new root `.env` and set **`PAIS_DEEPSEEK_API_KEY`**. This is the only required paid provider credential. Keep it on the backend; never put it in React, browser storage, a chat message, or Git.

```powershell
# Install frontend dependencies once
cd frontend
npm ci
cd ..

# Terminal 1, from the project root
.\scripts\dev.ps1 backend

# Terminal 2, from the project root
.\scripts\dev.ps1 frontend
```

Open **http://localhost:5173** and create an account. API documentation: **http://127.0.0.1:8001/docs**. Migrations run on startup. Configuration and relative database paths resolve from the project root even when the backend starts in another directory. Without a key, account, memory, project, and settings operations work; generation returns a configuration error.

## Linux setup

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python scripts/configure.py
# Edit .env to set PAIS_DEEPSEEK_API_KEY
cd frontend && npm ci && cd ..
sh scripts/dev.sh backend
# Second terminal, from the project root:
sh scripts/dev.sh frontend
```

## Local memory infrastructure

SQLite requires no separate service. Keyword retrieval works immediately. To enable **Chroma and local Sentence Transformers embeddings**, install the optional group and set `PAIS_ENABLE_SEMANTIC=true`:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-memory.txt
```

The first synchronization downloads `all-MiniLM-L6-v2`; subsequent embeddings run locally. CPU PyTorch wheels are recommended. No paid embeddings are used. Queue reconciliation in Settings to rebuild derived indices. Maintenance processes the outbox every five minutes.

For **Neo4j Community**, set a nonempty `PAIS_NEO4J_PASSWORD` and run:

```sh
docker compose --profile graph up -d neo4j
```

Set `PAIS_NEO4J_URI=bolt://localhost:7687` for a native backend, or `bolt://neo4j:7687` in Compose. SQLite remains authoritative; derived retrieval is filtered through owned, verified SQL records.

## Isolated execution

Start Docker Desktop's Linux engine on Windows or Docker Engine on Linux, then:

```sh
docker build -f sandbox/Dockerfile -t pais-sandbox:local .
```

Run the backend natively for direct Docker access. Ask PAIS to compare algorithms, then inspect and approve the exact program in Agent activity. Approved project tests also run in this image. Generated code never falls back to the host.

Containers use a non-root user, read-only root, no network/socket/credentials, dropped capabilities, CPU/RAM/process/time/output limits, and a disposable Docker-managed work volume. Validated artifacts are copied out before cleanup. Read [security limitations](docs/SECURITY.md), including aggregate disk quotas and container kernel isolation.

Text/Markdown/CSV/Python uploads become pending memory candidates. PDFs are parsed by a fixed program **inside Docker**, with page, text, size and time limits. Uploads are limited to 200 KB. PDF extraction is text-only; OCR is not implemented.

## Compose application

```sh
python scripts/configure.py
# Set the DeepSeek key in .env
docker compose up --build -d
```

Open http://localhost:8080. Ports bind to loopback. The default Compose backend has no Docker control socket; experiments and PDFs need the native-backend configuration or a separately provisioned execution controller. Semantic dependencies are optional and require extending the backend image. See [operations](docs/OPERATIONS.md). The development assistant does not deploy the application automatically.

## Workflows

- **Memory:** say “My preferred backend framework is FastAPI.” After successful completion, inspect the preference and source in Digital twin. Project preferences remain separate. Conflicts and model proposals need confirmation.
- **Research:** submit an objective in Research lab. PAIS retrieves real metadata/available abstracts, validates citation IDs, and stores reports and untested hypotheses. Discovery alone establishes neither relevance nor scientific novelty.
- **Development:** create a project and submit an objective. Inspect exact file content and current hashes before approval. The coding agent can inspect, write, restore versions, checkpoint Git, create `pais/` branches, and request sandbox tests. Nothing pushes, merges, or deploys.
- **Autonomy:** explicitly authorize recurring tasks in Settings. Spending/tool limits still apply. Reflection creates proposals; it cannot rewrite prompts, permissions, budgets, or source.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check backend/app backend/tests scripts --select F,E9
cd frontend
npm run build
npm exec playwright test
```

The browser configuration uses installed Edge on Windows. For Linux, change its browser channel and backend executable to `.venv/bin/python`. Fixtures and test providers are injected only by tests; runtime has no fake-model mode.

For real container checks, set `PAIS_TEST_DOCKER=1` then run `python -m pytest backend/tests/test_sandbox_live.py -q`. `python scripts/check_sources.py` saves actual scholarly responses under ignored `storage/validation/`. Fixture tests do not prove live DeepSeek behavior.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [API and event contract](docs/API.md)
- [Security and privacy](docs/SECURITY.md)
- [Routing and cost controls](docs/COSTS.md)
- [Operations, backups and troubleshooting](docs/OPERATIONS.md)
- [Plan](IMPLEMENTATION_PLAN.md) and [implementation status](IMPLEMENTATION_STATUS.md)

`backend/requirements.lock` records the core Windows Python environment; `backend/requirements-memory.lock` includes the verified optional local ML dependencies. They contain platform-specific packages and are not Linux installation files. Frontend installations use `package-lock.json`. Produce target-platform dependency locks and pin container digests before production release.
