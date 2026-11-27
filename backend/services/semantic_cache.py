"""Two-tier Semantic Cache service for the Saul legal chatbot.

Tier 1 (L1): In-memory LRU cache for exact/normalized repeat queries (0ms, 0 API calls).
Tier 2 (L2): Persistent Pinecone namespace ('semantic-cache') for semantically similar
             legal queries using cosine similarity >= SEMANTIC_CACHE_THRESHOLD.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from collections import OrderedDict
from typing import Any, Optional

from config import settings
from models.schemas import SourceDocument
from services.vector_store import VectorStoreService

logger = logging.getLogger(__name__)

# Pinecone metadata limit is 40 KB; keep answer + sources safely below it.
MAX_PINECONE_ANSWER_BYTES = 28000


class SemanticCacheService:
    """Manages L1 in-memory LRU and L2 Pinecone semantic caching."""

    def __init__(self, vector_store: VectorStoreService) -> None:
        self._vector_store = vector_store
        self._index = vector_store._index
        self._namespace = settings.SEMANTIC_CACHE_NAMESPACE
        self._threshold = settings.SEMANTIC_CACHE_THRESHOLD
        self._ttl = settings.SEMANTIC_CACHE_TTL_SECONDS
        self._max_memory_items = settings.SEMANTIC_CACHE_MAX_MEMORY_ITEMS

        # L1 cache: normalized_query -> {"answer", "sources", "created_at"}
        self._memory_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()

        # Observability counters
        self._hits_l1 = 0
        self._hits_l2 = 0
        self._misses = 0

        logger.info(
            "SemanticCacheService initialised — namespace=%s, threshold=%.2f, ttl=%ds",
            self._namespace,
            self._threshold,
            self._ttl,
        )

    @staticmethod
    def _normalize_query(query: str) -> str:
        """Normalize whitespace and casing for L1 exact matching."""
        return " ".join(query.strip().lower().split())

    @staticmethod
    def _query_id(normalized_query: str) -> str:
        """Deterministic Pinecone vector ID for a normalized query."""
        digest = hashlib.sha256(normalized_query.encode("utf-8")).hexdigest()
        return f"sc_{digest[:32]}"

    def _is_expired(self, created_at: float) -> bool:
        """Return True if a cached entry has exceeded TTL."""
        if self._ttl <= 0:
            return False
        return (time.time() - created_at) > self._ttl

    def _put_memory(
        self, normalized_query: str, answer: str, sources: list[SourceDocument], created_at: float
    ) -> None:
        """Insert or refresh an entry in the bounded L1 LRU cache."""
        if normalized_query in self._memory_cache:
            self._memory_cache.move_to_end(normalized_query)
        self._memory_cache[normalized_query] = {
            "answer": answer,
            "sources": sources,
            "created_at": created_at,
        }
        while len(self._memory_cache) > self._max_memory_items:
            self._memory_cache.popitem(last=False)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def lookup(
        self, query: str
    ) -> tuple[Optional[dict[str, Any]], Optional[list[float]]]:
        """Check L1 memory cache, then L2 Pinecone semantic cache.

        Returns:
            (cache_hit_dict_or_None, computed_query_embedding_or_None)
            Returning the computed embedding on a cache miss lets the RAG pipeline
            reuse it directly for statutory retrieval without a second embedding call.
        """
        if not settings.SEMANTIC_CACHE_ENABLED or not query.strip():
            return None, None

        norm_query = self._normalize_query(query)

        # --- L1: In-memory exact match ---
        entry = self._memory_cache.get(norm_query)
        if entry is not None:
            if not self._is_expired(entry["created_at"]):
                self._memory_cache.move_to_end(norm_query)
                self._hits_l1 += 1
                logger.info("Semantic cache L1 HIT for query: '%s'", norm_query[:60])
                return {
                    "answer": entry["answer"],
                    "sources": entry["sources"],
                    "cache_score": 1.0,
                    "tier": "memory",
                }, None
            else:
                del self._memory_cache[norm_query]

        # --- L2: Pinecone semantic similarity lookup ---
        embedding: Optional[list[float]] = None
        try:
            embedding = self._vector_store.embed_query(query)
            resp = self._index.query(
                vector=embedding,
                top_k=1,
                namespace=self._namespace,
                include_metadata=True,
            )
            matches = getattr(resp, "matches", []) or []
            if matches:
                top_match = matches[0]
                score = float(getattr(top_match, "score", 0.0))
                meta = getattr(top_match, "metadata", {}) or {}
                created_at = float(meta.get("created_at", 0))

                if score >= self._threshold and not self._is_expired(created_at):
                    answer = meta.get("answer", "")
                    if answer:
                        raw_sources = json.loads(meta.get("sources", "[]"))
                        sources = [SourceDocument(**src) for src in raw_sources]
                        self._put_memory(norm_query, answer, sources, created_at)
                        self._hits_l2 += 1
                        logger.info(
                            "Semantic cache L2 HIT (score=%.4f) for query: '%s'",
                            score,
                            norm_query[:60],
                        )
                        return {
                            "answer": answer,
                            "sources": sources,
                            "cache_score": round(score, 4),
                            "tier": "pinecone",
                        }, embedding
        except Exception as exc:
            logger.warning("Semantic cache L2 lookup failed (continuing without cache): %s", exc)

        self._misses += 1
        return None, embedding

    def store(
        self,
        query: str,
        answer: str,
        sources: list[SourceDocument],
        embedding: Optional[list[float]] = None,
    ) -> None:
        """Persist a query-response pair in both L1 and L2 semantic caches."""
        if not settings.SEMANTIC_CACHE_ENABLED or not query.strip() or not answer.strip():
            return

        norm_query = self._normalize_query(query)
        now = time.time()

        # Store in L1
        self._put_memory(norm_query, answer, sources, now)

        # Guard Pinecone 40KB metadata limit
        if len(answer.encode("utf-8")) > MAX_PINECONE_ANSWER_BYTES:
            logger.info("Skipping Pinecone cache upsert: answer exceeds metadata size guard.")
            return

        try:
            vec = embedding or self._vector_store.embed_query(query)
            # Keep compact source previews in metadata
            compact_sources = [src.model_dump() for src in sources[:5]]
            sources_json = json.dumps(compact_sources)
            if len(sources_json.encode("utf-8")) > 6000:
                sources_json = "[]"

            self._index.upsert(
                vectors=[
                    {
                        "id": self._query_id(norm_query),
                        "values": vec,
                        "metadata": {
                            "query": norm_query[:500],
                            "answer": answer,
                            "sources": sources_json,
                            "created_at": int(now),
                        },
                    }
                ],
                namespace=self._namespace,
            )
            logger.info("Stored response in semantic cache for query: '%s'", norm_query[:60])
        except Exception as exc:
            logger.warning("Failed to store entry in Pinecone semantic cache: %s", exc)

    def clear(self) -> bool:
        """Invalidate all entries in both L1 memory and L2 Pinecone namespace."""
        self._memory_cache.clear()
        try:
            self._index.delete(delete_all=True, namespace=self._namespace)
            logger.info("Cleared semantic cache (L1 + Pinecone namespace '%s').", self._namespace)
            return True
        except Exception as exc:
            # Pinecone returns NotFound if the namespace has no vectors yet
            if "not found" in str(exc).lower() or "404" in str(exc):
                return True
            logger.warning("Failed to clear Pinecone semantic cache: %s", exc)
            return False

    def get_stats(self) -> dict[str, Any]:
        """Return cache hit/miss metrics and storage counts."""
        l2_count = 0
        try:
            stats = self._index.describe_index_stats()
            namespaces = getattr(stats, "namespaces", {}) or {}
            if self._namespace in namespaces:
                ns_stats = namespaces[self._namespace]
                l2_count = getattr(ns_stats, "vector_count", 0)
        except Exception as exc:
            logger.warning("Failed to read Pinecone cache stats: %s", exc)

        total_requests = self._hits_l1 + self._hits_l2 + self._misses
        hit_rate = (
            round((self._hits_l1 + self._hits_l2) / total_requests, 4)
            if total_requests > 0
            else 0.0
        )
        return {
            "enabled": settings.SEMANTIC_CACHE_ENABLED,
            "threshold": self._threshold,
            "ttl_seconds": self._ttl,
            "l1_items": len(self._memory_cache),
            "l2_vectors": l2_count,
            "hits_l1": self._hits_l1,
            "hits_l2": self._hits_l2,
            "misses": self._misses,
            "hit_rate": hit_rate,
        }
