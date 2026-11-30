"""Chat router — /api/chat and /api/health endpoints."""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse

from models.schemas import ChatRequest, ChatResponse, HealthResponse, TTSRequest
from security import require_admin
from services.rag_service import RAGService
from services.tts_service import TTSService
from services.vector_store import VectorStoreService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["chat"])


# ---------------------------------------------------------------------------
# Dependency helpers
# ---------------------------------------------------------------------------

def get_vector_store(request: Request) -> VectorStoreService:
    """Pull the shared VectorStoreService from app state."""
    return request.app.state.vector_store


def get_rag_service(request: Request) -> RAGService:
    """Pull the shared RAGService from app state."""
    return request.app.state.rag_service


def get_tts_service(request: Request) -> TTSService:
    """Pull the shared TTSService from app state."""
    return request.app.state.tts_service


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post(
    "/tts",
    summary="Generate Saul Goodman voice audio",
)
async def tts(
    payload: TTSRequest,
    tts_service: TTSService = Depends(get_tts_service),
) -> StreamingResponse:
    """Convert Saul's counsel into streaming audio MP3."""
    if not payload.text or not payload.text.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="text cannot be empty",
        )

    try:
        return StreamingResponse(
            tts_service.stream_speech(payload.text),
            media_type="audio/mpeg",
            headers={
                "Accept-Ranges": "bytes",
                "Cache-Control": "public, max-age=3600",
            },
        )
    except Exception as exc:
        logger.exception("TTS generation error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Speech synthesis failed: {exc}",
        ) from exc

@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="Send a message and receive a RAG-powered legal response",
)
async def chat(
    payload: ChatRequest,
    rag_service: RAGService = Depends(get_rag_service),
) -> ChatResponse:
    """Process a chat request through the RAG pipeline.

    - Retrieves relevant legal document chunks from ChromaDB.
    - Sends the conversation + retrieved context to OpenAI.
    - Returns the answer with source citations.
    """
    if not payload.messages:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="messages list cannot be empty",
        )

    try:
        response = await rag_service.chat(
            messages=payload.messages, session_id=payload.session_id
        )
        return response
    except RuntimeError as exc:
        logger.error("RAG pipeline error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to generate response: {exc}",
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected error in /api/chat")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred. Please try again.",
        ) from exc


@router.post(
    "/chat/stream",
    summary="Stream a RAG-powered legal response via Server-Sent Events",
)
async def chat_stream(
    payload: ChatRequest,
    rag_service: RAGService = Depends(get_rag_service),
) -> StreamingResponse:
    """Stream tokens as they are generated so the client receives instant feedback."""
    if not payload.messages:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="messages list cannot be empty",
        )

    async def _event_generator():
        try:
            async for event in rag_service.chat_stream(
                messages=payload.messages, session_id=payload.session_id
            ):
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as exc:
            logger.exception("Unexpected error in /api/chat/stream: %s", exc)
            yield f"data: {json.dumps({'type': 'error', 'detail': 'An unexpected error occurred. Please try again.'})}\n\n"

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Health check for the API and vector store",
)
async def health(
    vector_store: VectorStoreService = Depends(get_vector_store),
) -> HealthResponse:
    """Return the health status of the API and Pinecone."""
    try:
        doc_count = await asyncio.to_thread(vector_store.get_document_count)
        vector_db_status = "ok"
    except Exception as exc:
        logger.error("Vector store health check failed: %s", exc)
        doc_count = 0
        vector_db_status = f"error: {exc}"

    return HealthResponse(
        status="ok",
        vector_db_status=vector_db_status,
        document_count=doc_count,
    )


@router.get(
    "/cache/stats",
    summary="Inspect semantic cache statistics",
)
async def cache_stats(request: Request) -> dict:
    """Return hit/miss metrics and stored vector counts for the semantic cache."""
    semantic_cache = getattr(request.app.state, "semantic_cache", None)
    if semantic_cache is None:
        return {"enabled": False}
    return await asyncio.to_thread(semantic_cache.get_stats)


@router.delete(
    "/cache",
    summary="Clear all semantic cache entries",
    dependencies=[Depends(require_admin)],
)
async def clear_cache(request: Request) -> dict[str, str]:
    """Invalidate both L1 memory and L2 Pinecone semantic cache entries."""
    semantic_cache = getattr(request.app.state, "semantic_cache", None)
    if semantic_cache is not None:
        semantic_cache.clear()
    return {"message": "Semantic cache cleared."}
