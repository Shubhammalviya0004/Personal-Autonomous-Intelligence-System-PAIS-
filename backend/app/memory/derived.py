"""Optional rebuildable adapters. SQL ownership and verification always filter retrieval."""

import logging
import threading
from sqlalchemy import select, or_
from app.database.models import SyncOutbox, Memory, KnowledgeEntity, now

logger = logging.getLogger("pais.derived")


class DerivedStores:
    def __init__(self, db, settings):
        self.db, self.settings = db, settings
        self._collection = None
        self._encoder = None
        self._graph = None
        self._initialization_lock = threading.RLock()

    def collection(self):
        with self._initialization_lock:
            return self._initialize_collection()

    def _initialize_collection(self):
        if self._collection is None:
            import chromadb
            from chromadb.config import Settings as ChromaSettings
            from sentence_transformers import SentenceTransformer

            self._encoder = SentenceTransformer(
                self.settings.embedding_model,
                device="cpu",
                trust_remote_code=False,
                cache_folder=str(self.settings.storage_dir / "models"),
                model_kwargs={"use_safetensors": True},
            )
            self._collection = chromadb.PersistentClient(
                path=str(self.settings.chroma_path), settings=ChromaSettings(anonymized_telemetry=False)
            ).get_or_create_collection(
                "pais_memories", metadata={"hnsw:space": "cosine"}, embedding_function=None
            )
        return self._collection

    def graph(self):
        if self._graph is None:
            from neo4j import GraphDatabase

            self._graph = GraphDatabase.driver(
                self.settings.neo4j_uri,
                auth=(self.settings.neo4j_user, self.settings.neo4j_password.get_secret_value()),
                connection_timeout=3,
                connection_acquisition_timeout=3,
                max_transaction_retry_time=1,
            )
        return self._graph

    def semantic_search(self, user_id, query, limit):
        if not self.settings.enable_semantic:
            return {}
        try:
            collection = self.collection()
            result = collection.query(
                query_embeddings=self._encoder.encode([query]).tolist(),
                n_results=limit,
                where={"user_id": user_id},
                include=["distances"],
            )
            return {
                identifier: max(0, 1 - distance)
                for identifier, distance in zip(result["ids"][0], result["distances"][0])
            }
        except Exception as error:
            logger.warning("semantic_search_unavailable", extra={"error_type": type(error).__name__})
            return {}

    def sync(self, limit=50):
        if not self.settings.enable_semantic and not self.settings.neo4j_uri:
            return 0
        completed = 0
        with self.db.session() as session:
            jobs = session.scalars(
                select(SyncOutbox)
                .where(SyncOutbox.status == "pending")
                .order_by(SyncOutbox.created_at)
                .limit(limit)
            ).all()
            for job in jobs:
                memory = session.get(Memory, job.memory_id)
                active = memory and memory.verification_status in {"user_confirmed", "explicit_user"}
                try:
                    if self.settings.enable_semantic:
                        collection = self.collection()
                        if active:
                            collection.upsert(
                                ids=[memory.id],
                                embeddings=self._encoder.encode([memory.content]).tolist(),
                                metadatas=[{"user_id": job.user_id}],
                            )
                        else:
                            collection.delete(ids=[job.memory_id])
                    if self.settings.neo4j_uri:
                        driver = self.graph()
                        driver.execute_query(
                            "MATCH (m:MemoryRef {id:$id, user_id:$u}) DETACH DELETE m",
                            id=job.memory_id,
                            u=job.user_id,
                        )
                        if active:
                            entities = session.scalars(
                                select(KnowledgeEntity).where(
                                    KnowledgeEntity.memory_id == memory.id,
                                    KnowledgeEntity.user_id == job.user_id,
                                )
                            ).all()
                            for entity in entities:
                                driver.execute_query(
                                    "MERGE (u:UserRef {id:$u}) MERGE (m:MemoryRef {id:$m, user_id:$u}) "
                                    "SET m.kind=$kind MERGE (e:EntityRef {name:$name, user_id:$u}) "
                                    "SET e.label=$label MERGE (u)-[:HAS_MEMORY]->(m) MERGE (m)-[r:RELATES_TO]->(e) SET r.kind=$relation",
                                    u=job.user_id,
                                    m=memory.id,
                                    kind=memory.memory_type,
                                    name=entity.name,
                                    label=entity.label,
                                    relation=entity.relation,
                                )
                        driver.execute_query(
                            "MATCH (e:EntityRef {user_id:$u}) WHERE NOT (e)<-[:RELATES_TO]-(:MemoryRef {user_id:$u}) DETACH DELETE e",
                            u=job.user_id,
                        )
                    job.status = "completed"
                    job.last_error = ""
                    completed += 1
                except Exception as error:
                    job.attempts += 1
                    job.last_error = type(error).__name__
                    # Retry on the next maintenance tick. No record content or credentials in logs.
                    logger.warning("derived_sync_failed", extra={"error_type": type(error).__name__})
        return completed

    def rebuild(self, user_id):
        with self.db.session() as session:
            for memory in session.scalars(select(Memory).where(Memory.user_id == user_id)).all():
                session.add(SyncOutbox(user_id=user_id, memory_id=memory.id, operation="upsert"))

    def graph_search(self, user_id, query):
        if not self.settings.neo4j_uri:
            return {"available": False, "relationships": [], "reason": "Neo4j is not configured"}
        try:
            records, _, _ = self.graph().execute_query(
                "MATCH (seed:EntityRef {user_id:$u}) WHERE toLower(seed.name) CONTAINS toLower($q) OR toLower($q) CONTAINS toLower(seed.name) "
                "MATCH (seed)<-[:RELATES_TO]-(m:MemoryRef {user_id:$u}) WITH DISTINCT m "
                "MATCH (m)-[r:RELATES_TO]->(e:EntityRef {user_id:$u}) "
                "RETURN DISTINCT m.id AS memory_id, e.name AS entity, r.kind AS relation LIMIT 30",
                u=user_id,
                q=query,
            )
        except Exception as error:
            logger.warning("graph_search_unavailable", extra={"error_type": type(error).__name__})
            return {"available": False, "relationships": [], "reason": type(error).__name__}
        with self.db.session() as session:
            allowed = set(
                session.scalars(
                    select(Memory.id).where(
                        Memory.user_id == user_id,
                        Memory.verification_status.in_(["explicit_user", "user_confirmed"]),
                        or_(Memory.expiration_at.is_(None), Memory.expiration_at > now()),
                    )
                )
            )
        return {"available": True, "relationships": [dict(r) for r in records if r["memory_id"] in allowed]}

    def close(self):
        if self._graph:
            self._graph.close()
