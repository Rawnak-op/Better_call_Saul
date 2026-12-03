import { useState, useEffect, useCallback, useRef } from 'react';
import { v4 as uuidv4 } from 'uuid';
import { api } from '../api/client';

const SESSIONS_STORAGE_KEY = 'saul_recent_sessions';
const ACTIVE_SESSION_KEY = 'saul_active_session_id';

/**
 * Helper to load all stored sessions from localStorage.
 */
function loadStoredSessions() {
  try {
    const raw = localStorage.getItem(SESSIONS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch (e) {
    console.warn('Failed to load stored sessions:', e);
    return [];
  }
}

/**
 * Helper to save sessions to localStorage.
 */
function saveStoredSessions(sessions) {
  try {
    // Strip base64 image blobs before persisting to avoid localStorage 5MB quota exhaustion
    const compact = sessions.map((session) => ({
      ...session,
      messages: Array.isArray(session.messages)
        ? session.messages.map(({ image: _img, ...rest }) => rest)
        : [],
    }));
    localStorage.setItem(SESSIONS_STORAGE_KEY, JSON.stringify(compact));
  } catch (e) {
    console.warn('Failed to save sessions:', e);
  }
}

export function useChat() {
  const [sessions, setSessions] = useState(() => loadStoredSessions());
  const [activeSessionId, setActiveSessionId] = useState(() => {
    return localStorage.getItem(ACTIVE_SESSION_KEY) || uuidv4();
  });
  const [messages, setMessages] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const [isStreaming, setIsStreaming] = useState(false);
  const abortControllerRef = useRef(null);
  const activeSessionIdRef = useRef(activeSessionId);

  useEffect(() => {
    activeSessionIdRef.current = activeSessionId;
  }, [activeSessionId]);

  // Sync activeSessionId with localStorage
  useEffect(() => {
    localStorage.setItem(ACTIVE_SESSION_KEY, activeSessionId);
  }, [activeSessionId]);

  // When active session changes, load its messages
  useEffect(() => {
    const current = sessions.find((s) => s.id === activeSessionId);
    if (current && Array.isArray(current.messages)) {
      setMessages(current.messages);
    } else {
      setMessages([]);
    }
  }, [activeSessionId]);

  // Persist messages of active session whenever messages change
  const persistSessionMessages = useCallback((newMessages, explicitSessionId) => {
    const targetId = explicitSessionId || activeSessionId;
    setSessions((prev) => {
      const existingIndex = prev.findIndex((s) => s.id === targetId);
      const firstUserMsg = newMessages.find((m) => m.role === 'user');
      const title = firstUserMsg
        ? firstUserMsg.content.slice(0, 32).trim() + (firstUserMsg.content.length > 32 ? '...' : '')
        : 'New Legal Query';

      let updated;
      if (existingIndex >= 0) {
        updated = [...prev];
        updated[existingIndex] = {
          ...updated[existingIndex],
          title: updated[existingIndex].title === 'New Legal Query' ? title : updated[existingIndex].title,
          messages: newMessages,
          updatedAt: new Date().toISOString(),
        };
      } else {
        updated = [
          {
            id: targetId,
            title,
            messages: newMessages,
            createdAt: new Date().toISOString(),
            updatedAt: new Date().toISOString(),
          },
          ...prev,
        ];
      }
      saveStoredSessions(updated);
      return updated;
    });
  }, [activeSessionId]);

  /**
   * Start a brand new conversation session.
   */
  const startNewChat = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    const newId = uuidv4();
    setActiveSessionId(newId);
    setMessages([]);
    setIsLoading(false);
    setIsStreaming(false);
  }, []);

  /**
   * Switch to an existing past conversation.
   */
  const switchSession = useCallback((sessionId) => {
    if (sessionId === activeSessionId) return;
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setActiveSessionId(sessionId);
    setIsLoading(false);
    setIsStreaming(false);
  }, [activeSessionId]);

  /**
   * Delete an existing conversation session.
   */
  const deleteSession = useCallback((sessionId) => {
    setSessions((prev) => {
      const filtered = prev.filter((s) => s.id !== sessionId);
      saveStoredSessions(filtered);
      return filtered;
    });

    if (sessionId === activeSessionId) {
      const newId = uuidv4();
      setActiveSessionId(newId);
      setMessages([]);
    }
  }, [activeSessionId]);

  /**
   * Send a user message and fetch Saul's response.
   * Supports optional base64 image proof attachment.
   */
  const sendMessage = useCallback(
    async (content, image = null) => {
      if ((!content.trim() && !image) || isLoading || isStreaming) return;

      const targetSessionId = activeSessionId;
      const userMessage = {
        id: uuidv4(),
        role: 'user',
        content: content.trim(),
        image: image || null,
        sources: [],
        timestamp: new Date(),
        error: false,
      };

      const updatedMessages = [...messages, userMessage];
      setMessages(updatedMessages);
      setIsLoading(true);
      setIsStreaming(false);
      persistSessionMessages(updatedMessages, targetSessionId);

      const controller = new AbortController();
      abortControllerRef.current = controller;
      const assistantId = uuidv4();
      let streamedContent = '';
      let streamStarted = false;
      let donePayload = null;

      try {
        // Build the history payload for the API
        const history = updatedMessages
          .filter((m) => !m.error)
          .map(({ role, content, image }) => ({
            role,
            content,
            image: image || undefined,
          }));

        await api.chatStream(history, targetSessionId, {
          signal: controller.signal,
          onToken: (token) => {
            if (activeSessionIdRef.current !== targetSessionId) return;
            streamedContent += token;
            if (!streamStarted) {
              streamStarted = true;
              setIsLoading(false);
              setIsStreaming(true);
              const streamingMsg = {
                id: assistantId,
                role: 'assistant',
                content: streamedContent,
                sources: [],
                cached: false,
                cacheScore: null,
                isStreaming: true,
                timestamp: new Date(),
                error: false,
              };
              setMessages([...updatedMessages, streamingMsg]);
            } else {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId ? { ...m, content: streamedContent } : m
                )
              );
            }
          },
          onDone: (evt) => {
            donePayload = evt;
          },
        });

        if (activeSessionIdRef.current !== targetSessionId) return;

        const finalContent =
          (donePayload && donePayload.answer) ||
          streamedContent ||
          'I could not generate a response.';

        const assistantMessage = {
          id: assistantId,
          role: 'assistant',
          content: finalContent,
          sources: (donePayload && donePayload.sources) || [],
          cached: Boolean(donePayload && donePayload.cached),
          cacheScore: donePayload?.cache_score ?? null,
          isStreaming: false,
          timestamp: new Date(),
          error: false,
        };

        const finalMessages = [...updatedMessages, assistantMessage];
        setMessages(finalMessages);
        persistSessionMessages(finalMessages, targetSessionId);
      } catch (err) {
        if (err?.name === 'AbortError') return;
        const errorMessage = {
          id: uuidv4(),
          role: 'assistant',
          content: `⚠️ **Connection error:** ${err.message}\n\nPlease ensure the Saul backend is running at the configured API URL.`,
          sources: [],
          isStreaming: false,
          timestamp: new Date(),
          error: true,
        };
        const errorMessages = [...updatedMessages, errorMessage];
        setMessages(errorMessages);
        persistSessionMessages(errorMessages, targetSessionId);
      } finally {
        if (abortControllerRef.current === controller) {
          abortControllerRef.current = null;
        }
        setIsLoading(false);
        setIsStreaming(false);
      }
    },
    [messages, isLoading, isStreaming, activeSessionId, persistSessionMessages]
  );

  return {
    messages,
    isLoading,
    isStreaming,
    sessionId: activeSessionId,
    sessions,
    sendMessage,
    startNewChat,
    switchSession,
    deleteSession,
    clearChat: startNewChat,
  };
}
