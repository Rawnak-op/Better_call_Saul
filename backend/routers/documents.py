"""Documents router — upload, list, and delete legal documents."""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status

from config import settings
from models.schemas import (
    DocumentInfo,
    DocumentListResponse,
    DocumentUploadResponse,
)
from security import require_admin
from services.document_processor import SUPPORTED_EXTENSIONS, DocumentProcessor
from services.vector_store import VectorStoreService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])

# ---------------------------------------------------------------------------
# Dependency helpers
# ---------------------------------------------------------------------------

def get_vector_store(request: Request) -> VectorStoreService:
    return request.app.state.vector_store


def get_document_processor(request: Request) -> DocumentProcessor:
    return request.app.state.document_processor


def _validate_file_signature(suffix: str, sample: bytes) -> bool:
    """Verify real file content/magic bytes match the declared extension."""
    if not sample:
        return False
    if suffix == ".pdf":
        return sample.lstrip().startswith(b"%PDF-")
    if suffix == ".docx":
        return sample.startswith((b"PK\x03\x04", b"PK\x05\x06"))
    if suffix in (".txt", ".html", ".htm"):
        if b"\x00" in sample:
            return False
        if sample.startswith((b"MZ", b"\x7fELF", b"%PDF-", b"PK\x03\x04")):
            return False
        try:
            sample.decode("utf-8")
        except UnicodeDecodeError:
            try:
                sample.decode("latin-1")
            except UnicodeDecodeError:
                return False
        return True
    return False


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and ingest a legal document (PDF, DOCX, TXT, HTML)",
    dependencies=[Depends(require_admin)],
)
async def upload_document(
    request: Request,
    file: UploadFile = File(..., description="Document file to upload and index"),
    vector_store: VectorStoreService = Depends(get_vector_store),
    processor: DocumentProcessor = Depends(get_document_processor),
) -> DocumentUploadResponse:
    """Persist a file to disk, parse it, chunk it, and add it to Pinecone."""
    # --- Sanitize filename & validate extension ---
    raw_name = file.filename or "unknown"
    filename = Path(raw_name).name
    if not filename or filename in (".", ".."):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid filename.",
        )
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=(
                f"File type '{suffix}' is not supported. "
                f"Accepted types: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
            ),
        )

    # --- Save file with size guard ---
    docs_dir = Path(settings.DOCUMENTS_DIR)
    docs_dir.mkdir(parents=True, exist_ok=True)
    dest_path = docs_dir / filename
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    try:
        total_written = 0
        checked_signature = False
        with dest_path.open("wb") as buffer:
            while chunk := await file.read(1024 * 1024):
                if not checked_signature:
                    checked_signature = True
                    if not _validate_file_signature(suffix, chunk[:4096]):
                        raise HTTPException(
                            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                            detail=f"File contents do not match declared '{suffix}' format.",
                        )
                total_written += len(chunk)
                if total_written > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
                    )
                buffer.write(chunk)
        if not checked_signature:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty.",
            )
        logger.info("Saved uploaded file: %s (%d bytes)", dest_path, total_written)
    except HTTPException:
        dest_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        logger.error("Failed to save file '%s': %s", filename, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Could not save file: {exc}",
        ) from exc
    finally:
        await file.close()

    # --- Parse + chunk (offloaded from event loop) ---
    try:
        raw_docs = await asyncio.to_thread(processor.process_file, dest_path)
        chunks = await asyncio.to_thread(processor.split_documents, raw_docs)
    except (ValueError, RuntimeError) as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    # --- Add to vector store (offloaded from event loop) ---
    try:
        chunks_added = await asyncio.to_thread(vector_store.add_documents, chunks, filename)
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        logger.error("Vector store ingestion failed for '%s': %s", filename, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to index document: {exc}",
        ) from exc

    semantic_cache = getattr(request.app.state, "semantic_cache", None)
    if semantic_cache is not None:
        semantic_cache.clear()

    return DocumentUploadResponse(
        filename=filename,
        status="success",
        chunks_created=chunks_added,
        message=f"Successfully processed '{filename}' into {chunks_added} searchable chunks.",
    )


@router.get(
    "",
    response_model=DocumentListResponse,
    summary="List all ingested documents",
)
async def list_documents(
    vector_store: VectorStoreService = Depends(get_vector_store),
) -> DocumentListResponse:
    """Return metadata for every document currently indexed in ChromaDB."""
    docs_dir = Path(settings.DOCUMENTS_DIR)
    source_names = vector_store.get_document_names()

    document_infos: list[DocumentInfo] = []
    for name in source_names:
        file_path = docs_dir / name
        suffix = Path(name).suffix.lower().lstrip(".")

        # Try to get the real modification date; fall back to now
        if file_path.exists():
            mtime = file_path.stat().st_mtime
            upload_date = datetime.fromtimestamp(mtime, tz=timezone.utc).strftime(
                "%Y-%m-%d %H:%M:%S UTC"
            )
        else:
            upload_date = "unknown"

        chunk_count = vector_store.get_chunk_count_for_source(name)
        document_infos.append(
            DocumentInfo(
                filename=name,
                file_type=suffix,
                upload_date=upload_date,
                chunk_count=chunk_count,
            )
        )

    return DocumentListResponse(documents=document_infos)


@router.delete(
    "/{filename}",
    summary="Remove a document from the vector store and disk",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_admin)],
)
async def delete_document(
    request: Request,
    filename: str,
    vector_store: VectorStoreService = Depends(get_vector_store),
) -> dict[str, str]:
    """Delete all chunks for *filename* from Pinecone and remove the file from disk."""
    safe_name = Path(filename).name
    if not safe_name or safe_name != filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid filename.",
        )

    # Remove from vector store (offloaded from event loop)
    deleted = await asyncio.to_thread(vector_store.delete_document, safe_name)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{safe_name}' not found in the knowledge base.",
        )

    # Remove from disk (best-effort; don't fail if already gone)
    file_path = Path(settings.DOCUMENTS_DIR) / safe_name
    try:
        file_path.unlink(missing_ok=True)
        logger.info("Deleted file from disk: %s", file_path)
    except Exception as exc:
        logger.warning("Could not delete file from disk: %s — %s", file_path, exc)

    semantic_cache = getattr(request.app.state, "semantic_cache", None)
    if semantic_cache is not None:
        await asyncio.to_thread(semantic_cache.clear)

    return {"message": f"Document '{safe_name}' successfully removed."}
