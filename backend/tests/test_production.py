"""Automated backend tests for security, semantic caching, and RAG continuity."""
from __future__ import annotations

import os
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

# Ensure backend/ is on sys.path and minimal env vars exist before importing config
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("OPENAI_API_KEY", "test-openai-key")
os.environ.setdefault("PINECONE_API_KEY", "test-pinecone-key")

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from config import settings
from models.schemas import ChatMessage, SourceDocument
from routers import chat as chat_router
from routers import documents as docs_router
from security import SlidingWindowRateLimiter, require_admin, security_and_rate_limit_middleware
from services.rag_service import RAGService
from services.semantic_cache import SemanticCacheService


class TestSecurityAndRateLimiting(unittest.IsolatedAsyncioTestCase):
    """Verify admin auth fail-closed behavior and sliding-window rate limiting."""

    async def test_require_admin_fails_closed_in_production_without_key(self) -> None:
        with patch.object(settings, "ENVIRONMENT", "production"), patch.object(
            settings, "ADMIN_API_KEY", ""
        ):
            with self.assertRaises(HTTPException) as ctx:
                await require_admin(x_admin_key=None, authorization=None)
            self.assertEqual(ctx.exception.status_code, 403)

    async def test_require_admin_validates_headers(self) -> None:
        with patch.object(settings, "ENVIRONMENT", "production"), patch.object(
            settings, "ADMIN_API_KEY", "super-secret-admin-key"
        ):
            # Missing key -> 401
            with self.assertRaises(HTTPException) as ctx_missing:
                await require_admin(x_admin_key=None, authorization=None)
            self.assertEqual(ctx_missing.exception.status_code, 401)

            # Wrong key -> 401
            with self.assertRaises(HTTPException) as ctx_wrong:
                await require_admin(x_admin_key="wrong", authorization=None)
            self.assertEqual(ctx_wrong.exception.status_code, 401)

            # Valid X-Admin-Key -> passes
            await require_admin(x_admin_key="super-secret-admin-key", authorization=None)

            # Valid Bearer token -> passes
            await require_admin(x_admin_key=None, authorization="Bearer super-secret-admin-key")

    def test_sliding_window_rate_limiter(self) -> None:
        limiter = SlidingWindowRateLimiter(window_seconds=60)
        for _ in range(3):
            allowed, retry = limiter.check("chat:1.2.3.4", limit=3)
            self.assertTrue(allowed)
            self.assertEqual(retry, 0)

        # 4th request in same minute is blocked
        allowed, retry = limiter.check("chat:1.2.3.4", limit=3)
        self.assertFalse(allowed)
        self.assertGreaterEqual(retry, 1)

        # Different IP is unaffected
        allowed_other, _ = limiter.check("chat:5.6.7.8", limit=3)
        self.assertTrue(allowed_other)


class TestSemanticCacheService(unittest.TestCase):
    """Verify L1 LRU, L2 Pinecone lookup/store, TTL expiry, and invalidation."""

    def _make_cache(self) -> tuple[SemanticCacheService, MagicMock, MagicMock]:
        mock_index = MagicMock()
        mock_vs = MagicMock()
        mock_vs._index = mock_index
        mock_vs.embed_query.return_value = [0.1] * 8
        cache = SemanticCacheService(vector_store=mock_vs)
        return cache, mock_vs, mock_index

    def test_l1_normalized_hit_and_clear(self) -> None:
        cache, mock_vs, mock_index = self._make_cache()
        src = [SourceDocument(title="CrPC.pdf", page=41, chunk="Section 41A", relevance_score=0.88)]

        cache.store("What is Section 41A CrPC?", "Notice before arrest.", src)
        hit, emb = cache.lookup("  what is   section 41a crpc? ")

        self.assertIsNotNone(hit)
        self.assertEqual(hit["tier"], "memory")
        self.assertEqual(hit["answer"], "Notice before arrest.")
        self.assertIsNone(emb)
        self.assertEqual(cache.get_stats()["hits_l1"], 1)

        cache.clear()
        mock_index.delete.assert_called_once_with(delete_all=True, namespace=settings.SEMANTIC_CACHE_NAMESPACE)
        self.assertEqual(len(cache._memory_cache), 0)

    def test_l2_pinecone_hit_promotes_to_l1(self) -> None:
        cache, mock_vs, mock_index = self._make_cache()
        mock_index.query.return_value = SimpleNamespace(
            matches=[
                SimpleNamespace(
                    score=0.94,
                    metadata={
                        "answer": "Anticipatory bail under Section 438 CrPC.",
                        "sources": "[]",
                        "created_at": int(time.time()),
                    },
                )
            ]
        )

        hit, emb = cache.lookup("Explain anticipatory bail in India")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["tier"], "pinecone")
        self.assertEqual(hit["cache_score"], 0.94)
        self.assertIsNotNone(emb)

        # Second lookup should hit L1 memory
        hit2, _ = cache.lookup("Explain anticipatory bail in India")
        self.assertEqual(hit2["tier"], "memory")

    def test_l2_miss_returns_embedding_for_reuse(self) -> None:
        cache, mock_vs, mock_index = self._make_cache()
        mock_index.query.return_value = SimpleNamespace(
            matches=[SimpleNamespace(score=0.72, metadata={"answer": "Other", "created_at": int(time.time())})]
        )

        hit, emb = cache.lookup("Brand new query")
        self.assertIsNone(hit)
        self.assertEqual(emb, [0.1] * 8)


class TestRAGCacheIntegration(unittest.IsolatedAsyncioTestCase):
    """Verify RAGService uses semantic cache only for eligible Turn-1 text queries."""

    async def test_follow_up_and_images_bypass_semantic_cache(self) -> None:
        mock_vs = MagicMock()
        mock_vs.similarity_search.return_value = []
        mock_cache = MagicMock()

        rag = RAGService(vector_store=mock_vs, semantic_cache=mock_cache)
        rag._llm = MagicMock()
        rag._llm.ainvoke = AsyncMock(return_value=SimpleNamespace(content="Here is what I need to know..."))

        # Multi-turn follow-up -> bypasses cache and does not reset to cold greeting
        resp = await rag.chat(
            [
                ChatMessage(role="user", content="I got caught in a drug bust"),
                ChatMessage(role="assistant", content="Give me the details."),
                ChatMessage(role="user", content="what details do you want"),
            ]
        )
        mock_cache.lookup.assert_not_called()
        mock_cache.store.assert_not_called()
        self.assertFalse(resp.cached)

        # Image attached -> bypasses cache
        await rag.chat([ChatMessage(role="user", content="Check this FIR", image="data:image/png;base64,abc")])
        mock_cache.lookup.assert_not_called()


class TestFastAPISecurityIntegration(unittest.TestCase):
    """Verify HTTP security headers and admin route protection on FastAPI app."""

    def setUp(self) -> None:
        app = FastAPI()
        app.middleware("http")(security_and_rate_limit_middleware)
        app.include_router(chat_router.router, prefix="/api")
        app.include_router(docs_router.router, prefix="/api")

        mock_vs = MagicMock()
        mock_vs.get_document_count.return_value = 42
        mock_vs.delete_document.return_value = True
        app.state.vector_store = mock_vs
        app.state.document_processor = MagicMock()
        app.state.semantic_cache = MagicMock()
        app.state.rag_service = MagicMock()
        app.state.tts_service = MagicMock()

        self.client = TestClient(app)

    def test_security_headers_and_admin_route_protection(self) -> None:
        with patch.object(settings, "ENVIRONMENT", "production"), patch.object(
            settings, "ADMIN_API_KEY", "test-admin-secret"
        ):
            health_resp = self.client.get("/api/health")
            self.assertEqual(health_resp.status_code, 200)
            self.assertEqual(health_resp.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(health_resp.headers.get("X-Frame-Options"), "DENY")

            # Unauthenticated DELETE /api/cache -> 401
            unauth_cache = self.client.delete("/api/cache")
            self.assertEqual(unauth_cache.status_code, 401)

            # Authenticated DELETE /api/cache -> 200
            auth_cache = self.client.delete(
                "/api/cache", headers={"X-Admin-Key": "test-admin-secret"}
            )
            self.assertEqual(auth_cache.status_code, 200)

            # Unauthenticated DELETE /api/documents/ipc.pdf -> 401
            unauth_doc = self.client.delete("/api/documents/ipc.pdf")
            self.assertEqual(unauth_doc.status_code, 401)


if __name__ == "__main__":
    unittest.main()
