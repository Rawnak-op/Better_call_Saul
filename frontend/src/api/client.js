/**
 * API Client for the Saul backend.
 * All requests are fetch-based (no axios dependency).
 */

const BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

/**
 * Generic fetch wrapper with consistent error handling.
 * @param {string} path
 * @param {RequestInit} options
 * @returns {Promise<any>}
 */
async function request(path, options = {}) {
  const url = `${BASE_URL}${path}`;
  const response = await fetch(url, {
    headers: {
      'Content-Type': 'application/json',
      ...options.headers,
    },
    ...options,
  });

  if (!response.ok) {
    let errorMessage = `HTTP ${response.status}`;
    try {
      const errBody = await response.json();
      errorMessage = errBody.detail || errBody.message || errorMessage;
    } catch {
      // ignore JSON parse errors on error responses
    }
    throw new Error(errorMessage);
  }

  // Return null for 204 No Content
  if (response.status === 204) return null;

  return response.json();
}

export const api = {
  /**
   * Send a chat message to the backend.
   * @param {Array<{role: string, content: string}>} messages
   * @param {string} sessionId
   * @returns {Promise<{answer: string, sources: Array}>}
   */
  chat: async (messages, sessionId) => {
    return request('/api/chat', {
      method: 'POST',
      body: JSON.stringify({ messages, session_id: sessionId }),
    });
  },

  /**
   * Stream a chat response via Server-Sent Events (/api/chat/stream).
   * Falls back to JSON response parsing if the server returns application/json.
   * @param {Array<{role: string, content: string, image?: string}>} messages
   * @param {string} sessionId
   * @param {{ onToken?: (token: string) => void, onDone?: (data: any) => void, signal?: AbortSignal }} handlers
   * @returns {Promise<any>}
   */
  chatStream: async (messages, sessionId, { onToken, onDone, signal } = {}) => {
    const url = `${BASE_URL}/api/chat/stream`;
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify({ messages, session_id: sessionId }),
      signal,
    });

    if (!response.ok) {
      let errorMessage = `HTTP ${response.status}`;
      try {
        const errBody = await response.json();
        errorMessage = errBody.detail || errBody.message || errorMessage;
      } catch {
        // ignore JSON parse errors
      }
      throw new Error(errorMessage);
    }

    const contentType = response.headers.get('content-type') || '';
    if (!contentType.includes('text/event-stream') || !response.body) {
      const data = await response.json();
      if (onDone) onDone(data);
      return data;
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let accumulated = '';
    let finalEvent = null;

    const processFrame = (frame) => {
      const lines = frame.split(/\r?\n/);
      for (const line of lines) {
        if (!line.startsWith('data:')) continue;
        const rawJson = line.slice(5).trim();
        if (!rawJson) continue;
        const evt = JSON.parse(rawJson);
        if (evt.type === 'token' && evt.content) {
          accumulated += evt.content;
          if (onToken) onToken(evt.content);
        } else if (evt.type === 'done') {
          finalEvent = evt;
          if (onDone) onDone(evt);
        } else if (evt.type === 'error') {
          throw new Error(evt.detail || 'Failed to generate response.');
        }
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() || '';
      for (const frame of frames) {
        if (frame.trim()) {
          processFrame(frame);
        }
      }
    }

    buffer += decoder.decode();
    if (buffer.trim()) {
      processFrame(buffer);
    }

    return finalEvent || { answer: accumulated, sources: [], session_id: sessionId, cached: false };
  },

  /**
   * Request neural speech audio from backend for Saul Goodman voice.
   * @param {string} text
   * @returns {Promise<Blob>}
   */
  tts: async (text) => {
    const url = `${BASE_URL}/api/tts`;
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ text }),
    });

    if (!response.ok) {
      throw new Error(`TTS failed with status ${response.status}`);
    }

    return response.blob();
  },

  /**
   * Upload a document to the knowledge base.
   * Supports upload progress via XMLHttpRequest.
   * @param {File} file
   * @param {(progress: number) => void} onProgress
   * @returns {Promise<{filename: string, chunks: number, message: string}>}
   */
  uploadDocument: async (file, onProgress) => {
    return new Promise((resolve, reject) => {
      const formData = new FormData();
      formData.append('file', file);

      const xhr = new XMLHttpRequest();

      xhr.upload.addEventListener('progress', (event) => {
        if (event.lengthComputable && onProgress) {
          const percent = Math.round((event.loaded / event.total) * 100);
          onProgress(percent);
        }
      });

      xhr.addEventListener('load', () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText));
          } catch {
            resolve({ message: 'Upload complete' });
          }
        } else {
          let errorMessage = `HTTP ${xhr.status}`;
          try {
            const errBody = JSON.parse(xhr.responseText);
            errorMessage = errBody.detail || errBody.message || errorMessage;
          } catch {
            // ignore
          }
          reject(new Error(errorMessage));
        }
      });

      xhr.addEventListener('error', () => {
        reject(new Error('Network error during upload'));
      });

      xhr.addEventListener('abort', () => {
        reject(new Error('Upload aborted'));
      });

      xhr.open('POST', `${BASE_URL}/api/documents/upload`);
      xhr.send(formData);
    });
  },

  /**
   * Get all uploaded documents.
   * @returns {Promise<Array<{filename: string, chunks: number, size: number}>>}
   */
  getDocuments: async () => {
    return request('/api/documents');
  },

  /**
   * Delete a document from the knowledge base.
   * @param {string} filename
   * @returns {Promise<null>}
   */
  deleteDocument: async (filename) => {
    return request(`/api/documents/${encodeURIComponent(filename)}`, {
      method: 'DELETE',
      headers: { 'Content-Type': undefined }, // no body for DELETE
    });
  },

  /**
   * Check the API health status.
   * @returns {Promise<{status: string, version: string}>}
   */
  getHealth: async () => {
    return request('/api/health');
  },
};
