# API and execution contract

`/docs` provides interactive OpenAPI documentation. `/openapi.json` is the exact generated schema. Use `python scripts/export_openapi.py` for a reviewable file.

## Authentication

POST `/api/auth/register` and `/login` accept JSON `{email, password}` and return an access JWT and public user data. Passwords require 12–128 characters. Access tokens stay in browser memory. The refresh JWT is an HttpOnly, SameSite=Strict cookie; production adds Secure.

POST `/api/auth/refresh` rotates refresh tokens with an atomic database update. Send `X-PAIS-CSRF: 1`; browser origins must be allowlisted. `/logout` revokes the refresh token. Existing access JWTs expire after 30 minutes. GET `/auth/me` reads public account data; PATCH controls automatic memory extraction.

Resource routes require bearer authentication and ownership; foreign IDs return 404. Public surfaces are authentication entry points, static API schemas and `/healthz` liveness.

| Area | Routes under `/api` |
|---|---|
| Conversations | POST/GET `/conversations`; GET/DELETE `/conversations/{id}` |
| Chat | POST `/chat/stream` |
| Tasks | GET `/tasks`, `/tasks/{id}`, `/tasks/{id}/events`; POST `/tasks/{id}/cancel`, `/tasks/{id}/feedback` |
| Agents | GET `/agents` |
| Memory | GET/POST `/memories`; PATCH/DELETE `/memories/{id}`; POST `/memories/search`, `/memories/{id}/confirm`, `/memories/reconcile`; GET `/memories/{id}/versions` |
| Twin | GET `/twin` |
| Research | POST/GET `/research`; GET `/research/{id}`, `/papers`, `/experiments`, `/report` |
| Experiments | GET `/experiments`; GET `/experiments/runs/{id}/artifacts/{name}` |
| Projects | POST/GET `/projects`; GET `/projects/{id}`, `/projects/{id}/file?path=...`; POST `/projects/{id}/tasks` |
| Approvals | GET `/approvals`; POST `/approvals/{id}/approve` or `/reject` |
| Scheduling | GET/POST `/schedules`; DELETE `/schedules/{id}` |
| Reflection | GET `/reflections` |
| Monitoring | GET `/usage`, `/system/health`, `/system/metrics`, `/settings` |
| Uploads | POST `/uploads`, multipart `file` |

Conversation search accepts `q`, `offset`, `limit`. Message reads and memory lists support pagination. Memory search accepts `query`, optional `scope`, and `limit`. Conversation deletion can include `forget_memories=true`. Chat accepts `conversation_id`, `message`, `idempotency_key`, optional lower `token_budget` and `reasoning`. Research/project objectives use `objective` and `idempotency_key`. Reusing a key returns the same task; mismatched inputs return 409.

## SSE and cancellation

Chat responses set `X-Task-ID`. Each event has a persisted increasing ID:

```text
id: 1
event: task_started
data: {"task_id":"...","resumed":false}

event: token
data: {"text":"Hello"}
```

Events include `task_started`, `agent_started`, `tool_started`, `tool_completed`, `agent_completed`, `progress`, `token`, `approval_required`, `error`, `cancelled`, `completed`. Reconnect using GET `/tasks/{id}/events?after=N` or `Last-Event-ID`. Fetch streams carry bearer headers without putting tokens in URLs. Idle streams send heartbeat comments.

Observer disconnect does not cancel execution. Explicit cancellation propagates through active HTTP requests, graph work, tools and sandbox cleanup where supported. Uncertain provider requests keep reservations. Server restart marks active tasks `interrupted` instead of replaying ambiguous side effects. Awaiting approvals resume from persistent checkpoints.

## Exact approvals

Sensitive tools validate schemas/capabilities, persist canonical arguments and their hash, and pause before execution. The UI presents exact content, code, paths and hashes. Approval expires after 24 hours, applies once and cannot authorize changed arguments. File writes check the current file hash. Completed calls replay recorded results. A crash between a filesystem effect and recording completion remains ambiguous; inspect state before retrying. Exactly-once effects across filesystem and database transactions are not claimed.
