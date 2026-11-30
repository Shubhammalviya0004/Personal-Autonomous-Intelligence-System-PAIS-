# PAIS implementation plan

The workspace was empty on 2026-11-27. Build a local-first application, with SQLite as authority and optional derived stores. No deployment or external action is authorized by application-generated content.

## Responsibilities and dependencies

- `backend/app/core`: configuration, authentication, deterministic security policies.
- `backend/app/database`: SQLAlchemy records, transactions, migrations and ownership.
- `backend/app/llm`: provider-neutral interface, DeepSeek HTTP adapter, reservations and usage.
- `backend/app/orchestrator`: bounded LangGraph routing, persistent checkpoints, tasks and SSE events.
- `backend/app/agents`: typed capability definitions and shared model execution.
- `backend/app/memory`: versioned evidence, scope, retrieval and derived-store synchronization.
- `backend/app/research`: real source adapters, provenance, report construction.
- `backend/app/sandbox`: approved Docker execution; never host execution of generated code.
- `backend/app/development`: approved workspace files, reviewable diffs and sandbox testing.
- `backend/app/tools`: schemas, allowlists, approval and audit enforcement.
- `backend/app/scheduler`: explicit recurring jobs and maintenance.
- `backend/app/api`: authenticated REST interfaces and cancellation-aware streams.
- `frontend`: React/Vite workspace consuming those APIs; no provider credentials.

## Sequence and verification

1. Foundation: configuration, migrations, auth, conversations, model budgets, graph and streaming. Verify ownership, token rotation, budgets and durable state.
2. Digital twin: scoped memory with provenance, versioning and lifecycle. Verify global vs project preferences, secrets and deletion.
3. Derived stores: Chroma/local embeddings and controlled Neo4j graph, transactional outbox and reconciliation. Verify adapters with contract tests; live verification requires services/models.
4. Research: Crossref, arXiv, OpenAlex, PubMed adapters, paper provenance and bounded synthesis. Verify source parsing and citation validation; separately record live-source checks.
5. Experiments: approved non-root Docker jobs, bounded output and cancellation, actual artifact/result storage. Run container integration only if Docker daemon is available.
6. Development: repository inspection, proposed changes, hash-bound approval, confined writes, diffs, sandbox tests. Verify traversal and approval enforcement.
7. Autonomy: explicit schedules, controlled reflection, retry/continuation and recovery. Verify no automatic escalation or source/policy changes.
8. Interface and operations: connected workspace, Compose, documentation, backups and full local tests/build.

Record actual results and incomplete work in IMPLEMENTATION_STATUS.md. A passing unit test with injected fixtures is not a live provider, vector service, scientific result or Docker acceptance test.
