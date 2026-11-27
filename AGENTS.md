# AGENTS.md

Guidance for AI coding agents working in the **Better Call Saul** repository.

## Project Overview
**Better Call Saul** is a full-stack, multi-modal Indian criminal defense strategist and legal RAG application embodying Saul Goodman (Jimmy McGill). It is grounded in Indian penal and procedural law (IPC, Bharatiya Nyaya Sanhita 2023, CrPC, BNSS, Indian Evidence Act 1872, and NDPS) via Pinecone, OpenAI GPT-4o (chat + vision), and Fish Audio Drama 3 TTS.

- **Live Frontend:** `https://better-call-saul-1.onrender.com/`
- **Live Backend:** `https://better-call-saul-eboe.onrender.com/`

## Repository Layout
- `backend/` — FastAPI backend (Python 3.11)
  - `main.py` — App factory, security/rate-limit middleware, and `lifespan` initializing shared services on `app.state`
  - `config.py` — `pydantic-settings` configuration (`Settings`)
  - `security.py` — `require_admin` dependency (fail-closed in production) and per-IP sliding-window rate limiter
  - `models/schemas.py` — Pydantic request/response schemas (`ChatRequest`, `ChatResponse`, `TTSRequest`, etc.)
  - `routers/chat.py` — `/api/chat`, `/api/tts`, `/api/health`, `/api/cache/stats`, `/api/cache`
  - `routers/documents.py` — `/api/documents` upload, list, and delete endpoints (admin-protected mutations)
  - `tests/test_production.py` — Unit & FastAPI integration tests (`python3 -m unittest discover -s backend/tests -v`)
  - `services/rag_service.py` — Core RAG pipeline, `SAUL_SYSTEM_PROMPT`, multi-turn handling
  - `services/vector_store.py` — Pinecone vector store wrapper (`OpenAIEmbeddings` `text-embedding-3-small`)
  - `services/semantic_cache.py` — Two-tier semantic cache (L1 in-memory LRU + L2 Pinecone `semantic-cache` namespace)
  - `services/document_processor.py` — PDF, DOCX, TXT, HTML parsing and chunking
  - `services/tts_service.py` — Streaming TTS (`Fish Audio drama-3` -> `ElevenLabs` -> `OpenAI tts-1`)
  - `ingest.py` — Document ingestion script
- `frontend/` — React 18 + Vite + Tailwind CSS v4 frontend
  - `src/App.jsx` — Root layout, mobile `100dvh` responsive drawer, backend pre-warm fetch
  - `src/api/client.js` — Fetch-based API client (`/api/chat`, `/api/tts`, `/api/documents`)
  - `src/hooks/useChat.js` — Session/localStorage persistence and chat state
  - `src/hooks/useVoice.js` — Web Speech API STT + streaming TTS playback with client-side audio cache
  - `src/components/Chat/ChatWindow.jsx` — Header, message list, voice input, image attachment, composer
  - `src/components/Chat/MessageBubble.jsx` — User/Saul bubbles, Voice Note player, Instant Cache badge
  - `src/components/Chat/TypingIndicator.jsx` — Animated Saul thinking indicator
  - `src/index.css` — Tailwind v4 `@theme` tokens and top-level `@keyframes` animations

## Key Architecture & Invariants

1. **Multi-Turn RAG Continuity (`backend/services/rag_service.py`):**
   - Short follow-ups (e.g., *"what details do you want"*, *"it was 10 grams"*) lack statutory keywords on their own.
   - When `is_follow_up` (`len(user_messages) > 1`), `search_query` combines recent user turns, and the isolated greeting/off-topic router **must never** trigger on follow-ups—only on Turn 1 when `valid_chunks` is empty.

2. **Saul Persona & Lawyer Identity:**
   - Saul must act as a practicing Indian criminal defense attorney with full statutory mastery.
   - Never refer to Saul as an "AI assistant" or tell clients to "get an actual lawyer" / "consult a real lawyer".
   - Off-topic queries should be refused creatively in character (not with a generic canned response).

3. **Semantic Caching (`backend/services/semantic_cache.py`):**
   - **L1:** In-memory bounded `OrderedDict` LRU for normalized exact matches.
   - **L2:** Pinecone `semantic-cache` namespace (`SEMANTIC_CACHE_THRESHOLD = 0.90`, 7-day TTL).
   - **Eligibility:** Only standalone Turn 1 text queries with valid statutory chunks (`not is_follow_up and not has_images and valid_chunks`). Multi-turn consultations, image/evidence inspections, and off-topic jokes bypass cache.
   - **Invalidation:** Uploading or deleting documents in `backend/routers/documents.py` automatically clears both L1 and L2 caches.

4. **Voice Engine (`backend/services/tts_service.py`, `frontend/src/hooks/useVoice.js`):**
   - `/api/tts` returns `StreamingResponse` (`audio/mpeg`).
   - `TTSService` sends `model: drama-3` to Fish Audio and injects natural-language stage directions for Jimmy McGill delivery; markdown is stripped and spoken text is capped around 700 chars at sentence boundaries for low latency.

5. **UI Constraints (`frontend/`):**
   - Do **not** re-add the "View Legal Citations" toggle in `MessageBubble.jsx`.
   - Do **not** mention `(Ctrl+V)` in UI placeholders or hints (mobile-friendly).
   - Keep `@keyframes` **outside** `@theme { ... }` in `frontend/src/index.css` (Tailwind v4 ignores keyframes nested inside `@theme`).
   - Preserve the footer attribution (`© 2026 Rawnak Yadav` / dynamic year).

## Commands & Verification
- **Backend unit & integration tests:**
  ```bash
  python3 -m unittest discover -s backend/tests -v
  ```
- **Frontend production build (run after any frontend change):**
  ```bash
  npm --prefix frontend run build
  ```
- **Frontend dev server:**
  ```bash
  npm --prefix frontend run dev
  ```
- **Backend dev server:**
  ```bash
  cd backend && python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
  ```
- **Windows full-stack startup:**
  ```powershell
  .\start.ps1
  ```

## Deployment & Secrets
- Pushing to `main` triggers automatic Render deployments for both frontend and backend.
- Never commit `.env` files containing live API keys (`OPENAI_API_KEY`, `PINECONE_API_KEY`, `FISH_AUDIO_API_KEY`).
