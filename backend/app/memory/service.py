import math
import re
from datetime import datetime, timezone
from sqlalchemy import select, or_

from app.core.security import contains_secret, digest
from app.database.models import Memory, MemoryVersion, SyncOutbox, KnowledgeEntity, Preference, User, now


def serialize(record):
    return {column.name: getattr(record, column.name) for column in record.__table__.columns}


class MemoryService:
    def __init__(self, db, derived=None):
        self.db, self.derived = db, derived

    def create(
        self,
        user_id,
        content,
        *,
        memory_type="semantic",
        subject="",
        scope="global",
        source_id="user",
        source_type="manual",
        confidence=1.0,
        importance=0.5,
        verification="user_confirmed",
        expiration_at=None,
    ):
        content = content.strip()
        if not content or contains_secret(content):
            raise ValueError("Memory contains a possible secret or financial identifier")
        if expiration_at:
            expiry = datetime.fromisoformat(expiration_at)
            if expiry.tzinfo is None or expiry <= datetime.now(timezone.utc):
                raise ValueError("Expiration must be a future timestamp with a timezone")
            expiration_at = expiry.astimezone(timezone.utc).isoformat()
        fingerprint = digest(f"{memory_type}|{scope}|{content.casefold()}")
        with self.db.session() as session:
            duplicate = session.scalar(
                select(Memory).where(Memory.user_id == user_id, Memory.fingerprint == fingerprint)
            )
            if duplicate:
                return serialize(duplicate)
            conflict = (
                session.scalar(
                    select(Memory).where(
                        Memory.user_id == user_id,
                        Memory.subject == subject,
                        Memory.scope == scope,
                        Memory.verification_status.in_(["user_confirmed", "explicit_user"]),
                    )
                )
                if subject
                else None
            )
            if conflict:
                verification = "pending_confirmation"
            memory = Memory(
                user_id=user_id,
                content=content,
                memory_type=memory_type,
                subject=subject,
                scope=scope,
                source_id=source_id,
                source_type=source_type,
                confidence=confidence,
                importance=importance,
                verification_status=verification,
                fingerprint=fingerprint,
                expiration_at=expiration_at,
            )
            session.add(memory)
            session.flush()
            session.add(
                MemoryVersion(user_id=user_id, memory_id=memory.id, content=content, reason="created")
            )
            if memory_type == "preference":
                session.add(Preference(user_id=user_id, memory_id=memory.id, key=subject, scope=scope))
            self._entity(session, memory)
            session.add(SyncOutbox(user_id=user_id, memory_id=memory.id, operation="upsert"))
            return serialize(memory)

    def _entity(self, session, memory):
        if memory.subject:
            session.add(
                KnowledgeEntity(
                    user_id=memory.user_id,
                    memory_id=memory.id,
                    label="Preference" if memory.memory_type == "preference" else "Fact",
                    name=memory.subject,
                    relation="PREFERS" if memory.memory_type == "preference" else "KNOWS",
                )
            )

    def extract_explicit(self, user_id, text, source_id):
        """Conservative deterministic extraction. Other personal information requires explicit review."""
        with self.db.session() as session:
            if not session.get(User, user_id).memory_enabled:
                return []
        if contains_secret(text):
            return []
        patterns = [
            r"\bmy preferred (?P<subject>[\w -]{2,60}) is (?P<value>[^.!?\n]{1,160})",
            r"\bi (?:now )?prefer (?P<value>[^.!?\n]{1,160})",
        ]
        match = next((m for p in patterns if (m := re.search(p, text, re.I))), None)
        if not match:
            return []
        values = match.groupdict()
        value = values["value"].strip()
        scope = "global"
        project = re.search(r"\bfor (?:my |the )?(?P<name>[^.!?\n]{1,80}project[^.!?\n]*)", value, re.I)
        if project:
            scope = "project:" + project["name"].strip().casefold()
            value = value[: project.start()].strip()
        subject = values.get("subject") or (
            "backend framework"
            if re.search(r"\b(fastapi|django|flask)\b", value, re.I)
            else "general preference"
        )
        return [
            self.create(
                user_id,
                f"Preferred {subject}: {value}",
                memory_type="preference",
                subject=subject.casefold(),
                scope=scope,
                source_id=source_id,
                source_type="message",
                confidence=0.98,
                verification="explicit_user",
            )
        ]

    def search(self, user_id, query, scope=None, limit=8):
        semantic, graph_ids = {}, set()
        if self.derived:
            semantic = self.derived.semantic_search(user_id, query, limit * 3)
            graph = self.derived.graph_search(user_id, query)
            graph_ids = {item["memory_id"] for item in graph.get("relationships", [])}
        terms = set(re.findall(r"[\w]+", query.casefold())) - {
            "i",
            "my",
            "do",
            "which",
            "is",
            "the",
            "a",
            "for",
        }
        with self.db.session() as session:
            conditions = [
                Memory.user_id == user_id,
                Memory.verification_status.in_(["user_confirmed", "explicit_user"]),
                or_(Memory.expiration_at.is_(None), Memory.expiration_at > now()),
            ]
            if scope:
                conditions.append(Memory.scope.in_(["global", scope]))
            statement = select(Memory).where(*conditions)
            # Bound candidate reads; semantic results and keywords can bring older memories into the set.
            predicates = [
                Memory.content.ilike("%" + term.replace("%", "").replace("_", "") + "%") for term in terms
            ]
            if semantic:
                predicates.append(Memory.id.in_(semantic))
            if graph_ids:
                predicates.append(Memory.id.in_(graph_ids))
            if predicates:
                statement = statement.where(or_(*predicates))
            records = session.scalars(statement.order_by(Memory.updated_at.desc()).limit(200)).all()
            scored = []
            for memory in records:
                text = (memory.content + " " + memory.subject).casefold()
                relevance = sum(term in text for term in terms) / max(len(terms), 1)
                sem = semantic.get(memory.id, 0)
                graph_score = 1.0 if memory.id in graph_ids else 0.0
                if relevance == 0 and sem == 0 and graph_score == 0:
                    continue
                age = max(
                    (datetime.now(timezone.utc) - datetime.fromisoformat(memory.updated_at)).total_seconds()
                    / 86400,
                    0,
                )
                score = (
                    0.46 * relevance
                    + 0.20 * sem
                    + 0.10 * graph_score
                    + 0.08 * memory.importance
                    + 0.08 * memory.confidence
                    + 0.08 * math.exp(-age / 90)
                )
                scored.append((score, memory))
            scored.sort(key=lambda pair: pair[0], reverse=True)
            output = []
            for score, memory in scored[:limit]:
                memory.access_count += 1
                memory.last_accessed_at = now()
                output.append({**serialize(memory), "score": round(score, 4)})
            return output

    def correct(self, user_id, memory_id, content):
        from app.core.security import owned

        if contains_secret(content):
            raise ValueError("Memory contains a possible secret")
        with self.db.session() as session:
            memory = owned(session, Memory, memory_id, user_id)
            session.add(
                MemoryVersion(
                    user_id=user_id, memory_id=memory_id, content=memory.content, reason="user correction"
                )
            )
            memory.content = content
            memory.fingerprint = digest(f"{memory.memory_type}|{memory.scope}|{content.casefold()}")
            memory.verification_status = "user_confirmed"
            memory.confidence = 1.0
            memory.updated_at = now()
            session.add(SyncOutbox(user_id=user_id, memory_id=memory_id, operation="upsert"))
            return serialize(memory)

    def confirm(self, user_id, memory_id):
        from app.core.security import owned

        with self.db.session() as session:
            memory = owned(session, Memory, memory_id, user_id)
            if memory.subject:
                others = session.scalars(
                    select(Memory).where(
                        Memory.user_id == user_id,
                        Memory.subject == memory.subject,
                        Memory.scope == memory.scope,
                        Memory.id != memory_id,
                    )
                ).all()
                for other in others:
                    other.verification_status = "superseded"
                    session.add(SyncOutbox(user_id=user_id, memory_id=other.id, operation="delete"))
            memory.verification_status = "user_confirmed"
            session.add(SyncOutbox(user_id=user_id, memory_id=memory_id, operation="upsert"))
            return serialize(memory)

    def delete(self, user_id, memory_id):
        from app.core.security import owned

        with self.db.session() as session:
            memory = owned(session, Memory, memory_id, user_id)
            session.add(SyncOutbox(user_id=user_id, memory_id=memory_id, operation="delete"))
            session.delete(memory)

    def maintain(self):
        with self.db.session() as session:
            expired = session.scalars(
                select(Memory).where(Memory.expiration_at.is_not(None), Memory.expiration_at <= now())
            ).all()
            for memory in expired:
                session.add(SyncOutbox(user_id=memory.user_id, memory_id=memory.id, operation="delete"))
                session.delete(memory)
            return len(expired)
