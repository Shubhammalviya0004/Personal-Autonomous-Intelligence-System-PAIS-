# PAIS implementation status

Updated 2026-11-28 (Asia/Calcutta). This file distinguishes implemented capabilities, test fixtures, live checks and remaining production work. The project is an initial functional implementation, not a claim that every item in the brief is complete.

## Implemented

| Phase | Working scope | Limits |
|---|---|---|
| 1 Foundation | FastAPI, environment config, SQLAlchemy/Alembic, Argon2/JWT auth, refresh rotation, owned conversations/messages, bounded context/extractive summaries, persistent LangGraph, native tool calls, provider SSE, replayable task events, cancellation, usage reservations | Single worker; live DeepSeek behavior needs the user's key |
| 2 Digital twin | Explicit preference extraction, global/project scope, conflicts requiring confirmation, evidence/confidence/version metadata, expiry, corrections, deletion, secret filtering, keyword + optional semantic + graph ranking, memory dashboard | General personal facts are manual/pending proposals; no comprehensive automatic profile inference |
| 3 Graph | Controlled references, user partitions, parameterized Neo4j projection, entity-to-memory-to-entity retrieval, SQL filtering, outbox/retries/reconciliation, orphan-entity cleanup | General ontology extraction/entity resolution and arbitrary multi-hop reasoning remain limited |
| 4 Research | Real Crossref/arXiv/OpenAlex/PubMed adapters, bounded rate/retry logic, cache, source provenance, available abstracts, persisted papers/citations/hypotheses, structured report validation, PDF text parsing in Docker | Discovery relevance and source quality need review; no live model synthesis tested; no broad web crawler or paywall bypass |
| 5 Experiments | Exact-code approvals, non-root/no-network Docker, disposable work volumes, CPU/RAM/PID/time/output limits, stdout/stderr/exit/duration, artifact validation, actual result records, timeout/cancel cleanup | No aggregate volume disk quota or stronger VM isolation; CPU/RAM usage sampling not implemented |
| 6 Development | Owned projects/files, hash-bound approvals, atomic writes, before/after trace, unified diff, Git init/checkpoint/isolated branch, restore tool, sandbox pytest | No arbitrary existing-host-repo attachment, remote repository integration, automatic push/merge/deploy |
| 7 Autonomy | Fifteen agent capability definitions, native specialist routing, validated DAGs, safe parallel analysis, bounded retries, explicit recurring jobs, memory maintenance, reflection proposals, user feedback retained for retrieval | No uncontrolled source/prompt edits; automatic regression-based improvement evaluation/application remains incomplete |
| 8 Operations/UI | React responsive dark/light workspace, chat/activity/twin/research/development/settings, uploads, approvals, API docs, Compose, Dockerfiles, backups, Windows/Linux setup, security/cost/troubleshooting docs | Production hardening and complete end-to-end live acceptance still required |

## Verification recorded so far

- Combined core run: **43 passed, 6 skipped** (the skips required explicit live integration flags). A fifth live Docker/PDF test was subsequently added, so a default run now has seven opt-in skips. Provider/archive tests passed after final provider validation changes; foundation/memory tests were rerun after the origin/security changes (**12 passed**). Live checks below ran separately.
- Foundation/memory tests: **12 passed**.
- Approval/tool/cancellation, source parsing/citation and provider streaming tests: **18 passed**.
- Planning/Git tests: **3 passed**.
- Reliability/derived-store contracts/scheduler/backup/archive tests: **8 passed**. Later rerun of planning + reliability: **9 passed**.
- Final real Docker suite: **5 passed**, after fixing an output-limit kill race, a short daemon-control timeout and deprecated PDF-import output. Includes an actual seeded sorting comparison and PNG/JSON artifacts; non-root/no-network/read-only-root/no-socket/no-key checks; retained timeout output/output limits/cancellation; functional FastAPI CRUD pytest; and real PDF upload parsing inside Docker. Jobs are limited to two concurrent containers. This verifies execution mechanisms, not live LLM code-generation quality.
- Browser: **1 end-to-end test passed** on installed headless Edge, covering account registration, real API memory creation/correction, projects, research/settings navigation, privacy toggle, themes, browser credential-storage checks and 390 px layout. Visual review fixed a stylesheet defect; computed-style assertion now checks it.
- Frontend production build passed after final visual fixes.
- Alembic upgrade and `alembic check` passed; no schema drift detected.
- Final core + optional ML dependency check passed (`pip check`). Static checks passed and Alembic reported no schema drift. Generated OpenAPI is saved in `docs/openapi.json`.
- Live public scholarly discovery retrieved real records from Crossref, arXiv and OpenAlex without source errors. Actual response saved under ignored `storage/validation/live-sources.json`. Retrieval does not establish relevance or scientific findings.
- Live Neo4j: **1 passed**, covering synchronization, separate-user graph retrieval and physical deletion of memory references/orphan entities.
- Live Chroma + local Sentence Transformers/MiniLM: **1 passed**, covering real embeddings, separate-user retrieval, correction, SQL authorization filtering and physical deletion. Windows warned that its cache uses extra disk without symlink support; the test passed.
- Latest browser run also verifies refresh-cookie session restoration after reload. Localhost and numeric-loopback origins are explicitly supported.
- Backend/frontend Linux container images built successfully. Temporary Linux Compose runtime smoke passed: frontend/backend, migrations, registration, refresh/CSRF, owned memory CRUD/search and projects. Its test containers/network/volumes were removed after verification.
- No DeepSeek key was present/configured during development. No paid model calls or live LLM acceptance claims have been made.

## Local machine state at handoff

- Core and optional local-embedding dependencies are installed in `.venv`; frontend dependencies are installed.
- `.env` contains fresh local signing/graph secrets and an empty DeepSeek key. Numeric-loopback and localhost origins are configured.
- Docker Desktop was started; the workspace's Neo4j Community service remains available. The sandbox and application images were built.
- Temporary browser servers and Compose smoke-test resources were stopped/removed. The earlier timed-out test's orphan container/volume were explicitly removed.
- Start the application using the README after setting the DeepSeek key. No public deployment or external messaging occurred.

## Mandatory acceptance scenarios

| Scenario | Evidence / status |
|---|---|
| A Personal memory | Stored explicit FastAPI preference, provenance and inclusion in a new conversation's model context tested. Live model's natural answer pending key. |
| B Memory correction | Global/project isolation, pending conflicts, confirmation and versioned correction tested. |
| C Research | Real discovery and deterministic citation validation tested. End-to-end model-written cited report pending key; source relevance is not guaranteed. |
| D Sorting experiment | Actual seeded benchmark, correctness checks, chart/artifact capture and cleanup tested in Docker. Full natural-language-to-generated-experiment chain pending key. |
| E Software development | Confined file approval/resume and Git tested; functional FastAPI CRUD tests ran inside Docker. Full live-model plan/code/review chain pending key. |
| F Budget | Small token allocation and spending cap stop before model request; conservative reservations implemented. |
| G Security | Document injection remains pending data, unauthorized tool calls denied, traversal/archive/secret checks and container isolation tested. No universal injection-detection guarantee. |
| H Isolation | Two-account resource isolation tested, including real Neo4j and Chroma partitions. |
| I Cancellation | Active provider-call cancellation and actual Docker cancellation/cleanup tested. Source requests use cancellable HTTPX operations. |
| J Persistence | Restarted app preserves dialogue/tasks/checkpoints; pending approvals resume after restart. Interrupted effects are not automatically replayed. |

## Remaining release work

1. Configure the user's DeepSeek key locally and run live A/C/D/E with actual provider output, usage, citations and approval decisions. Verify default task context/budget under realistic longer conversations.
2. Extend the passing real Neo4j/Chroma checks to larger stores, rebuild after extended downtime and failure recovery. Reconciliation currently requeues authoritative records; complete stale-reference sweeps after restoring older backups still need implementation. `backend/requirements-memory.lock` records the verified optional Windows dependency set. Pin the embedding model revision for release.
3. Produce target-platform dependency locks and pin container base/image/model digests. The local Linux Compose smoke passed; broader Linux deployment/load/security evaluation remains. Default Compose intentionally lacks an execution socket. A dedicated execution-controller service is still needed for containerized production execution.
4. Add aggregate disk quotas, crash-time labelled-resource reconciliation and stronger sandboxing for higher-risk programs. Add actual CPU/RAM usage sampling.
5. Extend research relevance evaluation/full-text ingestion and legally retained document provenance, controlled experiment iteration/statistical validation, source contradiction verification, domain evaluation suites and richer plots. Do not claim novelty or scientific validation from metadata alone.
6. Implement broader evidence-based personal profile extraction, reviewed memory consolidation/summaries, procedural version management, richer goals/profile controls and entity resolution. Current mechanisms expose real memory categories without claiming a complete cognitive model.
7. Add regression-tested workflow/prompt improvement proposals and review/version workflows; no policy/source self-modification exists. External Gmail/Calendar/GitHub/GitLab integrations are not implemented.
8. Complete production authentication/privacy controls (MFA/recovery/email verification as needed), per-user tool grants/admin controls, distributed coordination if scaling, encryption/deletion policy, security review and load tests. Current service is intended for local controlled use.

## Exact continuation commands

```powershell
# Core checks, from repository root
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check backend/app backend/tests scripts --select F,E9
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini check

# Explicit live integration checks
$env:PAIS_TEST_DOCKER='1'
.\.venv\Scripts\python.exe -m pytest backend/tests/test_sandbox_live.py -q
$env:PAIS_TEST_GRAPH='1'
.\.venv\Scripts\python.exe -m pytest backend/tests/test_derived_live.py -k neo4j -q
$env:PAIS_TEST_SEMANTIC='1'
.\.venv\Scripts\python.exe -m pytest backend/tests/test_derived_live.py -k chroma -q
```

Run `scripts/dev.ps1 backend` and `scripts/dev.ps1 frontend` in separate terminals after setting the DeepSeek key. Never paste the key into this status file or chat.
