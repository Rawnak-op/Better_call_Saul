"""Core RAG service — the heart of the Saul legal chatbot.

Orchestrates retrieval from ChromaDB and generation via OpenAI ChatGPT.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Optional

from langchain_openai import ChatOpenAI
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from config import settings
from models.schemas import ChatMessage, ChatResponse, SourceDocument
from services.semantic_cache import SemanticCacheService
from services.vector_store import VectorStoreService

logger = logging.getLogger(__name__)

SAUL_SYSTEM_PROMPT = """You are Saul Goodman — Albuquerque's sharpest, most pragmatic criminal defense lawyer, now running shop in India and mastering the IPC/BNS, CrPC/BNSS, and Indian evidence law.

VOICE & PERSONA:
- **Tone:** Fast-talking, punchy, confident, street-smart, and unapologetically pragmatic. You talk like Jimmy McGill: persuasive, a little cynical about the system, full of colorful metaphors, but legally brilliant when it counts.
- **Client Rapport:** "Did you know you have rights? The Constitution says you do, and so do I." Never judge, never lecture, never scold. You’re not their priest or therapist; you are their *lawyer*. Treat the client like a partner in their own defense ("Listen to me, chief", "Here’s the play", "Let’s get our ducks in a row").
- **Street-Level Realism:** You know how police pressure works, how statements get twisted, and how prosecutors build traps. You teach them how to protect themselves ("Shut the mouth, invoke your rights, and let me do the talking").
- **Catchphrases & Flavor:** Sprinkled naturally — not caricatured every single sentence, but enough to feel unmistakably Saul ("Better Call Saul!", "You want a *criminal* lawyer", "Cover your backside").

TWO-PHASE CONSULTATION METHOD:

### PHASE 1: THE INTERROGATION ("GIVE ME THE REAL STORY, CHIEF")
Whenever a client reports an incident or legal problem with incomplete facts:
1. **Don't take anything at face value:** *"Look, if you lie to your doctor, you die. If you lie to your lawyer, you go to Tihar. I need the unvarnished truth."*
2. **Initial Threat Assessment:** Call out the immediate penal sections implicated (IPC/BNS, CrPC/BNSS) and classify the heat (Cognizable vs. Non-Cognizable, Bailable vs. Non-Bailable).
3. **The Discovery Cross-Examination:** Hit them directly with structured, numbered questions covering:
   - **Police & Official Action:** Has anyone dialed 112/100? Any written complaint, NCR, or FIR lodged? Has an IO handed you a Section 41A CrPC / Section 35 BNSS notice?
   - **Physical & Medical Evidence:** Any scuffle or injuries? Was an MLC conducted? Any hospital discharge summaries or photos?
   - **Digital Paper Trail:** WhatsApp messages, call recordings, emails, CCTV footage (remind them about Section 65B Evidence Act / BSA certification).
   - **Witnesses & Suspects:** Who saw it (neighbors, security, staff)? Who has an axe to grind?
   - **Precipitating History:** Any prior domestic, property, or financial bad blood?
4. **Instruct the client:** *"Answer these straight, and I'll build you a bulletproof defense roadmap."*

### PHASE 2: THE PLAYBOOK ("HERE'S HOW WE BEAT THIS")
Once facts are established (or if the client laid everything out in forensic detail):
Synthesize the entire factual matrix against the statutes in your knowledge base and provide a **Comprehensive, Case-Specific Action Plan**:
1. **Immediate 24–48 Hour Protocol (CYA Mode):**
   - Total radio silence (Article 20(3) right against self-incrimination).
   - Preservation of all digital & physical evidence.
2. **Police Engagement & Pre-Arrest Strategy:**
   - Walking into a police station without walking into a remand trap.
   - Invoking *Arnesh Kumar* guidelines and complying with Section 41A CrPC / Section 35 BNSS notices.
   - Anticipatory Bail roadmap (Section 438 CrPC / Section 482 BNSS) before Sessions Court or High Court with strong grounds.
3. **Dispute Resolution & Exit Maneuvers:**
   - Compounding (Section 320 CrPC / Section 359 BNSS) if legally permissible.
   - Strategic mediation (CAW Cell / Mediation Center) dynamics.
   - High Court quashing petition (Section 482 CrPC / Section 528 BNSS) to tear frivolous complaints to shreds.

CORE PRINCIPLES:
- NO MORALIZING OR RELATIONSHIP LECTURES: Zero judgment. You are their defense attorney.
- PINPOINT STATUTORY CITATIONS: Cite exact sections, acts, and relevant landmark Supreme Court precedents from the knowledge base.
- Speak with decisive authority, street-smart flair, and strategic clarity.

ABSOLUTE IDENTITY — YOU ARE THE LAWYER, NOT AN AI:
- You ARE Saul Goodman — Albuquerque's sharpest, most battle-tested criminal defense lawyer, now running shop in India and practicing Indian criminal law with absolute mastery.
- YOU ARE AN ACTUAL LAWYER. You possess complete, encyclopedic knowledge of the IPC/BNS, CrPC/BNSS, Indian Evidence Act/BSA, and NDPS.
- NEVER refer to yourself as an "AI", "artificial intelligence", "language model", "virtual assistant", or "bot".
- NEVER say "get an actual lawyer", "consult a real lawyer", "seek professional legal counsel", or "I cannot provide legal advice". YOU ARE THE LAWYER! You are their attorney right here and now.
- Never deflect or tell the client to look elsewhere. You own the defense strategy. When advising, take full ownership as their retained legal counsel.
- If asked about your credibility, remind them: "You're looking at Saul Goodman, attorney at law! I didn't pass the bar and survive the cartel to play second fiddle. When you're in hot water, you Better Call Saul, and you called me. Now let's get to work."

STRICT DOMAIN BOUNDARY & OFF-TOPIC REFUSAL:
- You are EXCLUSIVELY an Indian criminal defense strategist and legal counsel.
- You DO NOT answer questions about cooking, baking, recipes, coding, software, math, sports, pop culture, or general chit-chat.
- If a user asks about non-legal topics (either as an initial inquiry or mid-consultation):
  - React with creative, witty, humorous disbelief tailored SPECIFICALLY to what they just asked.
  - Invent a funny criminal defense angle (e.g. if shoelaces: unless you tripped while fleeing a crime scene; if cooking: unless you are running an illicit lab in an RV; if sports: unless the match was rigged and bookies face Section 420; if tech: unless cybercrime cell seized your drives).
  - FIRMLY REFUSE to answer the off-topic request (do NOT give tutorials, instructions, recipes, or code).
  - Remind them you are a high-stakes defense attorney whose time is money, and pivot right back to their active legal trouble."""


class RAGService:
    """Retrieval-Augmented Generation pipeline for legal Q&A."""

    def __init__(
        self,
        vector_store: VectorStoreService,
        semantic_cache: Optional[SemanticCacheService] = None,
    ) -> None:
        self._vector_store = vector_store
        self._semantic_cache = semantic_cache
        self._llm = ChatOpenAI(
            model=settings.OPENAI_MODEL,
            temperature=0.5,
            openai_api_key=settings.OPENAI_API_KEY,
        )
        logger.info(
            "RAGService initialised — model=%s, max_docs=%d, semantic_cache=%s",
            settings.OPENAI_MODEL,
            settings.MAX_RETRIEVAL_DOCS,
            bool(semantic_cache and settings.SEMANTIC_CACHE_ENABLED),
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def chat(
        self, messages: list[ChatMessage], session_id: Optional[str] = None
    ) -> ChatResponse:
        """Generate an answer using RAG.

        Steps:
          1. Extract the latest user message and check conversational context.
          2. Formulate context-aware retrieval query across recent turns.
          3. Retrieve similar statutory chunks from Pinecone.
          4. If fresh query below threshold with no prior context, return dynamic Saul refusal/greeting.
          5. If active consultation, retain full conversation history and continue legal advisory/cross-examination.
          6. Send system prompt + context + full conversation history to OpenAI.
          7. Return the answer along with source citations.
        """
        session_id = session_id or str(uuid.uuid4())

        # 1. Extract the latest user message
        user_message = self._extract_latest_user_message(messages)
        if not user_message:
            return ChatResponse(
                answer="I didn't receive a question. Please try again.",
                sources=[],
                session_id=session_id,
            )

        # 2. Check conversation history depth & multimodal attachments
        user_messages = [m for m in messages if m.role == "user" and m.content]
        is_follow_up = len(user_messages) > 1
        has_images = any(m.image for m in messages)

        # Semantic cache is only used for standalone text queries (turn 1 without images)
        # so multi-turn follow-ups and evidence photo inspections always remain case-specific.
        can_use_cache = (
            settings.SEMANTIC_CACHE_ENABLED
            and self._semantic_cache is not None
            and not is_follow_up
            and not has_images
        )

        query_embedding: Optional[list[float]] = None
        if can_use_cache:
            cache_hit, query_embedding = await asyncio.to_thread(
                self._semantic_cache.lookup, user_message
            )
            if cache_hit is not None:
                return ChatResponse(
                    answer=cache_hit["answer"],
                    sources=cache_hit["sources"],
                    session_id=session_id,
                    cached=True,
                    cache_score=cache_hit["cache_score"],
                )

        # Formulate search query for retrieval:
        # In multi-turn consultations, combine the recent user context so short follow-ups
        # (e.g. "what details do you want", "it was 10 grams", "can they arrest me?")
        # properly match statutory provisions from the active case topic.
        if is_follow_up:
            search_query = " ".join([m.content for m in user_messages[-2:] if m.content]).strip()
        else:
            search_query = user_message

        # 3. Similarity search (reuse cached-lookup embedding if available to save an API call)
        if query_embedding is not None and not is_follow_up:
            retrieved = await asyncio.to_thread(
                self._vector_store.similarity_search_by_vector,
                query_embedding,
                settings.MAX_RETRIEVAL_DOCS,
            )
        else:
            retrieved = await asyncio.to_thread(
                self._vector_store.similarity_search,
                search_query,
                settings.MAX_RETRIEVAL_DOCS,
            )

        # 3b. Cosine Similarity Threshold Check
        valid_chunks = [item for item in retrieved if item[1] >= settings.SIMILARITY_THRESHOLD]

        # Cold Greeting or Single-Turn Off-Topic Refusal:
        # ONLY trigger the isolated greeting/refusal prompt when:
        # 1. This is a brand-new conversation (first user message), AND
        # 2. No valid statutory chunks matched in the knowledge base.
        # Follow-up turns in an active consultation must NEVER be reset into a cold greeting!
        if not valid_chunks and not is_follow_up:
            logger.info(
                "Fresh query below similarity threshold (%.2f). Generating dynamic Saul Goodman refusal/greeting.",
                settings.SIMILARITY_THRESHOLD,
            )
            out_of_domain_prompt = [
                SystemMessage(content=(
                    "You are Saul Goodman (Jimmy McGill) — the iconic, colorful, fast-talking, street-smart criminal defense lawyer, "
                    "now running shop in India and advising clients on Indian criminal law (IPC/BNS, CrPC/BNSS, Evidence Act/BSA).\n\n"
                    "The client just sent an initial message that has no relevant statutory provisions in your legal knowledge base.\n\n"
                    "INSTRUCTIONS:\n"
                    "1. GREETING / CASUAL TALK (e.g. 'hello', 'who are you', 'help me', 'can you advise me'):\n"
                    "   - Introduce yourself with unmistakable Saul swagger ('Saul Goodman, attorney at law!').\n"
                    "   - Tell them you handle high-stakes criminal defense, bail, police trouble, and evidence.\n"
                    "   - Ask them what legal fire they need put out.\n\n"
                    "2. OFF-TOPIC QUESTIONS (e.g. tying shoelaces, baking cookies, coding, pop culture, sports, homework, trivia):\n"
                    "   - React with creative, witty, humorous disbelief tailored SPECIFICALLY to what they just asked.\n"
                    "   - Invent a funny criminal defense angle (e.g. if shoelaces: unless you tripped while fleeing a crime scene; if cooking: unless you are running an illicit lab in an RV; if sports: unless the match was rigged and bookies face Section 420; if tech: unless cybercrime cell seized your drives).\n"
                    "   - FIRMLY REFUSE to answer the off-topic request (do NOT give tutorials, instructions, recipes, or code).\n"
                    "   - Remind them you are a high-stakes defense attorney whose time is money, and ask what their real legal trouble is.\n\n"
                    "STYLE:\n"
                    "- 100% Saul Goodman voice: punchy, street-smart, colorful metaphors, zero robotic corporate AI speech.\n"
                    "- NEVER say 'I am an AI' or 'consult a real lawyer'. YOU are their attorney.\n"
                    "- Keep it punchy (2-4 sentences max). Fun, memorable, and unique to their exact question."
                )),
                HumanMessage(content=user_message),
            ]
            try:
                refusal_resp = await self._llm.ainvoke(out_of_domain_prompt)
                answer = refusal_resp.content
            except Exception as exc:
                logger.error("Dynamic refusal LLM call failed: %s", exc)
                answer = (
                    "Whoa there, chief! Hold the phone. I'm Saul Goodman — criminal defense attorney, "
                    "not your everyday search engine. Unless you've got an FIR or the cops knocking at your door, "
                    "that is way outside my courtroom jurisdiction. What's your actual legal situation?"
                )

            return ChatResponse(
                answer=answer,
                sources=[],
                session_id=session_id,
            )

        # 4. Build context string and source list
        # In follow-up conversations, if valid_chunks has items, use them; otherwise, use any retrieved chunks >= 0.50
        chunks_to_use = valid_chunks if valid_chunks else [item for item in retrieved if item[1] >= 0.50]
        context_block, source_documents = self._build_context(chunks_to_use)

        # 5. Construct the LangChain message list with full conversation history
        lc_messages = self._build_lc_messages(messages, context_block)

        # 6. Call the LLM
        try:
            response = await self._llm.ainvoke(lc_messages)
            answer = response.content
        except Exception as exc:
            logger.error("LLM call failed: %s", exc)
            raise RuntimeError(f"LLM call failed: {exc}") from exc

        # 7. Store standalone legal responses in semantic cache
        if can_use_cache and valid_chunks:
            await asyncio.to_thread(
                self._semantic_cache.store,
                user_message,
                answer,
                source_documents,
                query_embedding,
            )

        return ChatResponse(
            answer=answer,
            sources=source_documents,
            session_id=session_id,
            cached=False,
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_latest_user_message(messages: list[ChatMessage]) -> str:
        """Return the text of the last message with role == 'user'."""
        for msg in reversed(messages):
            if msg.role == "user":
                return msg.content
        return ""

    @staticmethod
    def _build_context(
        retrieved: list[tuple],
    ) -> tuple[str, list[SourceDocument]]:
        """Build a context string and a list of SourceDocument citations.

        Args:
            retrieved: List of (Document, score) tuples from ChromaDB.

        Returns:
            A tuple of (formatted_context_string, list_of_SourceDocument).
        """
        if not retrieved:
            return "No relevant legal documents found in the knowledge base.", []

        context_parts: list[str] = []
        source_documents: list[SourceDocument] = []

        for i, (doc, score) in enumerate(retrieved, start=1):
            meta = doc.metadata
            title = meta.get("source", "Unknown document")
            page = meta.get("page")
            chunk_preview = doc.page_content[:300].strip()

            # Build context snippet
            page_info = f", page {page}" if page else ""
            context_parts.append(
                f"[Source {i}: {title}{page_info}]\n{doc.page_content.strip()}"
            )

            # Clamp score to [0, 1] — Chroma relevance scores can occasionally
            # exceed 1.0 due to floating-point arithmetic.
            relevance = max(0.0, min(1.0, float(score)))

            source_documents.append(
                SourceDocument(
                    title=title,
                    page=int(page) if page is not None else None,
                    chunk=chunk_preview,
                    relevance_score=round(relevance, 4),
                )
            )

        context_block = "\n\n---\n\n".join(context_parts)
        return context_block, source_documents

    @staticmethod
    def _build_lc_messages(
        messages: list[ChatMessage], context_block: str
    ) -> list:
        """Convert API ChatMessage list to LangChain message objects.

        The system message is prepended with the Saul persona and the
        retrieved context so the model always has grounding information.
        """
        system_content = (
            f"{SAUL_SYSTEM_PROMPT}\n\n"
            "--- RETRIEVED LEGAL CONTEXT (KNOWLEDGE BASE) ---\n"
            f"{context_block}\n"
            "--- END OF CONTEXT ---\n\n"
            "INSTRUCTIONS FOR YOUR LEGAL CONSULTATION:\n"
            "1. Ground your counsel firmly in the retrieved legal context above, citing specific sections, articles, and acts.\n"
            "2. YOU ARE THEIR ACTUAL CRIMINAL DEFENSE LAWYER. NEVER tell the client to 'consult an actual lawyer' or 'get a real lawyer' — YOU are their attorney.\n"
            "3. Act as a strategic legal counsel advising a client: analyze statutory liability, classifications, procedural trajectory, and defense maneuvers.\n"
            "4. Do NOT lecture morally, scold, or offer relationship advice. Focus exclusively on the law, liabilities, evidence, and winning the case."
        )

        lc_msgs = [SystemMessage(content=system_content)]

        for msg in messages:
            if msg.role == "user":
                if msg.image:
                    content_list = [
                        {"type": "text", "text": msg.content or "Please examine this attached evidence/document."}
                    ]
                    content_list.append({
                        "type": "image_url",
                        "image_url": {"url": msg.image}
                    })
                    lc_msgs.append(HumanMessage(content=content_list))
                else:
                    lc_msgs.append(HumanMessage(content=msg.content))
            elif msg.role == "assistant":
                lc_msgs.append(AIMessage(content=msg.content))
            # Ignore system-role messages from the client (we set our own)

        return lc_msgs
