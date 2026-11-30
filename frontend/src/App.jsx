import { useState, useEffect, useRef } from 'react';
import { X } from 'lucide-react';
import { GoogleOAuthProvider } from '@react-oauth/google';
import { AuthProvider, useAuth } from './context/AuthContext';
import { useChat } from './hooks/useChat';
import { useAmbientCursorGlow, useInteractivePointerAllowed } from './hooks/usePointerEffects';
import Sidebar from './components/Sidebar/Sidebar';
import ChatWindow from './components/Chat/ChatWindow';
import AuthModal from './components/Auth/AuthModal';

const GOOGLE_CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID || '1008861057021-tuvpu1vq4drl4rfliui0gckpbgp5pgqv.apps.googleusercontent.com';

function AppContent() {
  const {
    messages,
    isLoading,
    isStreaming,
    sessionId,
    sessions,
    sendMessage,
    startNewChat,
    switchSession,
    deleteSession,
  } = useChat();

  const { isAuthModalOpen, setIsAuthModalOpen } = useAuth();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [backendStatus, setBackendStatus] = useState('connecting');
  const appContainerRef = useRef(null);
  const pointerAllowed = useInteractivePointerAllowed();

  useAmbientCursorGlow(appContainerRef, pointerAllowed);

  // Silently pre-warm the backend container and verify /api/health on mount
  useEffect(() => {
    const apiUrl = import.meta.env.VITE_API_URL || 'http://localhost:8000';
    let cancelled = false;
    let retryTimer = null;
    let attempts = 0;

    const pingHealth = () => {
      attempts += 1;
      fetch(`${apiUrl}/api/health`, { method: 'GET' })
        .then((res) => {
          if (cancelled) return;
          if (res.ok) {
            setBackendStatus('online');
          } else if (attempts < 3) {
            setBackendStatus('connecting');
            retryTimer = setTimeout(pingHealth, 4000);
          } else {
            setBackendStatus('degraded');
          }
        })
        .catch(() => {
          if (cancelled) return;
          if (attempts < 3) {
            setBackendStatus('connecting');
            retryTimer = setTimeout(pingHealth, 4000);
          } else {
            setBackendStatus('offline');
          }
        });
    };

    pingHealth();

    return () => {
      cancelled = true;
      if (retryTimer) clearTimeout(retryTimer);
    };
  }, []);

  // Close mobile sidebar drawer on Escape
  useEffect(() => {
    if (!sidebarOpen) return;
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') setSidebarOpen(false);
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [sidebarOpen]);

  const handleSelectPlaybook = (prompt) => {
    sendMessage(prompt);
    setSidebarOpen(false);
  };

  return (
    <div
      ref={appContainerRef}
      className="relative flex h-screen h-[100dvh] bg-dark text-slate-100 overflow-hidden"
    >
      {/* ── Ambient Legal Grid & Cursor Glow (decorative) ────── */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 saul-legal-grid opacity-80 z-0"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 saul-ambient-glow z-0"
      />

      {/* ── Mobile backdrop ──────────────────────────────────── */}
      {sidebarOpen && (
        <div
          aria-hidden="true"
          className="fixed inset-0 bg-black/65 z-20 md:hidden backdrop-blur-sm transition-opacity"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* ── Sidebar ──────────────────────────────────────────── */}
      <div
        className={`
          fixed md:relative z-30 md:z-10
          w-80 h-full flex-shrink-0
          transform transition-transform duration-300 ease-in-out
          ${sidebarOpen ? 'translate-x-0' : '-translate-x-full md:translate-x-0'}
        `}
      >
        <Sidebar
          sessions={sessions}
          activeSessionId={sessionId}
          onSelectSession={(id) => {
            switchSession(id);
            setSidebarOpen(false);
          }}
          onNewSession={() => {
            startNewChat();
            setSidebarOpen(false);
          }}
          onDeleteSession={deleteSession}
          onSelectPlaybook={handleSelectPlaybook}
        />
      </div>

      {/* ── Main chat panel ───────────────────────────────────── */}
      <main className="relative z-10 flex-1 flex flex-col min-w-0 h-full">
        {/* Chat window fills full height */}
        <div className="flex-1 min-h-0">
          <ChatWindow
            messages={messages}
            isLoading={isLoading}
            isStreaming={isStreaming}
            sendMessage={sendMessage}
            clearChat={startNewChat}
            onToggleSidebar={() => setSidebarOpen((prev) => !prev)}
            backendStatus={backendStatus}
          />
        </div>
      </main>

      {/* Mobile sidebar close button */}
      {sidebarOpen && (
        <button
          type="button"
          onClick={() => setSidebarOpen(false)}
          aria-label="Close navigation menu"
          title="Close menu"
          className="fixed top-4 right-4 z-40 p-2.5 rounded-full bg-dark-card/90 border border-gold/25 text-slate-300 hover:text-gold hover:border-gold/50 shadow-lg shadow-black/60 backdrop-blur-md transition-colors md:hidden"
        >
          <X className="w-4 h-4" />
        </button>
      )}

      {/* Sign In / Sign Up Modal */}
      <AuthModal
        isOpen={isAuthModalOpen}
        onClose={() => setIsAuthModalOpen(false)}
      />
    </div>
  );
}

export default function App() {
  return (
    <GoogleOAuthProvider clientId={GOOGLE_CLIENT_ID}>
      <AuthProvider>
        <AppContent />
      </AuthProvider>
    </GoogleOAuthProvider>
  );
}
