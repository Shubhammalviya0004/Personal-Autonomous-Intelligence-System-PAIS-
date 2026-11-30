# Architecture

```mermaid
flowchart LR
  UI[React] -->|JWT REST + SSE| API[FastAPI ownership]
  API --> DB[(SQLite authority)]
  API --> M[Task manager]
  M --> G[Persistent LangGraph]
  G --> L[Shared LLM service / budgets]
  L --> D[DeepSeek Flash / explicit Pro]
  G --> R[Capability tool registry]
  R --> H[Exact-argument approval]
  H --> W[Owned workspace / Git]
  H --> S[Restricted Docker job]
  R --> P[Fixed-origin scholarly APIs]
  DB --> O[Memory outbox]
  O --> C[(Chroma / local embeddings)]
  O --> N[(Neo4j references)]
  C --> F[SQL authorization filter]
  N --> F
  F --> G
```

Run one backend process. A filesystem lease prevents accidental duplicate workers against the same storage. Spending reservations, scheduler ownership, event sequencing and cancellation handles need one owner. Horizontal scaling requires a distributed queue, database-level budget locking and task leases first.

```mermaid
flowchart TD
  START --> prepare[Bounded authorized context]
  prepare -->|chat / development| agent[Selected agent]
  prepare -->|research| discover[Concurrent scholarly discovery]
  discover --> synthesize[Validated cited report]
  agent -->|final content| END
  agent -->|native calls / rounds remain| policy[Schema + capability checks]
  policy -->|read / safe analysis| execute[Execute and audit]
  policy -->|sensitive action| pause[Persist approval / graph interrupt]
  pause -->|decision / durable resume| policy
  execute --> agent
  synthesize --> END
```

Simple chat uses one model call. The supervisor selects specialists through native `delegate`; each receives only its registered tools. `plan_create` validates an ordered DAG with agents, dependencies, success criteria, retries, budgets, timeouts and approvals. `plan_execute` runs at most two independent analysis steps concurrently, validates `AgentOutput`, and leaves side effects in the approval graph. Conditional routing, dependency readiness, errors, rejection, cancellation and budget stops are deterministic branches. Delegation cannot recurse without bounds.

| Module | Responsibility |
|---|---|
| core | Configuration, JWTs, Argon2, path confinement, ownership |
| database | Indexed authority, transactions and Alembic migrations |
| llm | Provider protocol, streaming, retries, reservations and usage |
| agents | Fifteen capability definitions and structured analysis schemas |
| orchestrator | Graph checkpoints, plans, task lifecycle and durable events |
| memory | Scope, evidence, versions, conflicts, expiry and hybrid retrieval |
| research | Fixed-origin adapters, citation validation, hypotheses and reports |
| sandbox | Restricted Docker execution and validated artifacts |
| development | Atomic confined writes, traceable changes and controlled Git |
| tools | Schemas, capabilities, risk, exact approvals and audit |
| scheduler | Explicit recurring work and memory maintenance |
| api | Authenticated REST, cancellation-aware SSE and validated uploads |
| frontend | Chat, activity, twin, research, development and settings |

Working memory uses checkpoint state; messages/tasks/events provide episodic records. Authoritative memories support semantic, procedural, preference, profile, goal, episodic and reflective categories. Automatic personal extraction deliberately recognizes only explicit preference statements. Other personal assertions remain manual or pending proposals.

Retrieval combines bounded keyword candidates, optional embedding similarity, controlled graph connections, recency, importance and confidence. Graph traversal follows entity-to-memory-to-entity connections within the user's partition. General ontology extraction and arbitrary multi-hop reasoning are not implemented. Corrections enqueue upserts; deletion/expiry cascades SQL versions/entities/preferences and enqueues derived deletion. Reconciliation requeues current SQL memories. Stale derived entries cannot authorize retrieval. Conversation summaries preserve bounded earlier message excerpts without inventing abstractions.

Task feedback stores user-reported success/failure and source-linked reflective memory for future retrieval. Reflection-agent suggestions remain proposals. Neither mechanism alters core source or policy. Automated regression evaluation and application of prompt/workflow improvements remain a release gap.

Provider reasoning is never exposed as an event/API field. Thinking-mode continuity may persist privately in graph checkpoints. Delete the conversation to remove its checkpoints. Historical messages/tasks are separate records from extracted memory; deleting a memory does not rewrite historical dialogue. A provider-neutral protocol supports future local adapters; an Ollama runtime adapter is not included.
