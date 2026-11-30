# Security and privacy

## Implemented boundaries

- Argon2id passwords; JWT algorithm, issuer, audience, type and expiry validation; hashed rotating refresh tokens.
- Ownership checks on conversations, memory, projects, tasks, research, approvals, artifacts, schedules and event streams; foreign IDs return 404.
- Parameterized SQLAlchemy queries, foreign keys, indexed ownership, transactions and SQLite WAL.
- Strict native tool schemas, agent capability checks and canonical single-use approvals with expiry.
- Server-owned user/project roots; traversal, protected paths, symlinks, junctions, oversized files, likely secrets and stale file hashes are rejected.
- Fixed scholarly API origins with redirects disabled; no unrestricted URL-fetch, SQL or Cypher tool.
- Generated code only in restricted Docker; unavailable Docker never triggers a host fallback.
- Fixed-program PDF parsing inside Docker and XML external-entity protection. Documents and tool outputs are untrusted context, never authorization.
- Secret filtering for memory/uploads and redaction of likely credentials in persisted requests. No provider keys in frontend responses or browser storage.
- IP-based rate limits, bounded request bodies and tool output, audit records, safe error messages and graceful cancellation.

Prompt instructions supplement deterministic permissions. No claim is made that every malicious instruction can be classified perfectly. User confirmation of document relevance does not convert embedded instructions into trusted policy.

## Execution isolation

The trusted native backend controls its configured Docker daemon. Execution containers receive no daemon socket, credentials, host directory bind, network, privileged mode or elevated capability. UID/GID are 65534; root is read-only. Each job receives a new application-created Docker volume, removed after completion. `/tmp` is a 64 MB noexec tmpfs. Limits include one CPU, 512 MB RAM/swap, 64 processes, 64 MB per output file, configured timeout and bounded captured output. At most two jobs run concurrently. Artifact extraction restricts types, sizes and counts and rejects links/traversal. Unique resource names allow cleanup if the daemon's create response times out after creation.

The work volume has no aggregate disk quota. Containers share their kernel and are not protection against every kernel vulnerability. A host/daemon crash can leave resources labelled `pais.job`; inspect before removing them. Use a dedicated execution VM/daemon and stronger isolation such as gVisor, Kata or microVMs for higher-risk workloads. Do not expose a general Docker socket to a public-facing backend. Default Compose has no execution socket.

## Data retention

Memory deletion removes SQL memory/version/entity/preference records and queues physical derived deletion. SQL filtering stops future retrieval immediately; physical cleanup waits for healthy configured adapters. Backups, historical dialogue, task outputs and provider retention remain separate. Delete a conversation to remove its messages/task checkpoints; add `forget_memories=true` to also delete its extracted memories. Raw uploads are processed ephemerally, not archived; extracted chunks keep a source ID and PDF page text.

Database files, artifacts, source and backups are not application-encrypted. Use OS disk encryption and restrictive ACLs. Protect `.env` and runtime directories. Generated local signing secrets persist for restart stability. Production needs a strong configured secret and HTTPS.

## Release limitations

No account recovery, email verification, MFA, admin UI, per-user tool-grant UI, external integration credentials, comprehensive PII classification, distributed limiter or enterprise security audit is implemented. Roles are checked, while permissions are primarily agent-scoped and server-configured. Logout revokes refresh tokens; access tokens expire normally. Keep initial deployments on loopback until deployment-specific controls have been reviewed.

Reflection can store proposals but cannot change prompts, budgets, permissions or source. Email, financial, publishing and deployment tools are not registered. A future integration requires an adapter, deterministic permissions, audit and action-specific approval.
