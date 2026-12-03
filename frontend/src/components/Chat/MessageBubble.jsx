import React from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Volume2, Square, Loader2, Zap } from 'lucide-react';
import { SpotlightCard, MagneticButton } from '../UI/InteractivePrimitives';

/**
 * Formats a Date object into a human-readable time string (e.g. "2:34 PM").
 * @param {Date} date
 */
function formatTime(date) {
  if (!date) return '';
  return new Intl.DateTimeFormat('en-US', {
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  }).format(date instanceof Date ? date : new Date(date));
}

const SAFE_IMAGE_DATA_URL_RE = /^data:image\/(png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=\s]+$/i;

function isSafeImageUrl(url) {
  return typeof url === 'string' && SAFE_IMAGE_DATA_URL_RE.test(url);
}

/**
 * UserBubble — right-aligned gold bubble for user messages.
 * Supports rendering attached evidence/photos.
 */
function UserBubble({ message }) {
  const safeImage = isSafeImageUrl(message.image) ? message.image : null;

  return (
    <div className="flex justify-end items-end gap-2 group saul-message-enter">
      <div className="max-w-[85%] md:max-w-[75%] flex flex-col items-end">
        <div className="bg-gradient-to-br from-gold-light via-gold to-gold-dark text-dark rounded-2xl rounded-br-sm px-4 py-3 shadow-lg shadow-gold/20 border border-gold-light/40 space-y-2 transition-shadow duration-200 hover:shadow-gold/30">
          {safeImage && (
            <button
              type="button"
              onClick={() => window.open(safeImage, '_blank', 'noopener,noreferrer')}
              aria-label="Open attached case evidence image in full size"
              title="Click to view full image"
              className="block rounded-xl overflow-hidden border border-black/15 bg-black/5 max-w-sm cursor-pointer focus:outline-none"
            >
              <img
                src={safeImage}
                alt="Case Evidence / Proof"
                className="max-h-60 w-auto object-contain hover:opacity-95 transition-opacity"
              />
            </button>
          )}
          {message.content && (
            <p className="text-sm font-medium leading-relaxed whitespace-pre-wrap break-words">
              {message.content}
            </p>
          )}
        </div>
        <span className="text-xs text-slate-500 mt-1 opacity-75 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 transition-opacity">
          {formatTime(message.timestamp)}
        </span>
      </div>
    </div>
  );
}

/**
 * SaulBubble — left-aligned dark card with SAUL avatar for assistant messages.
 * Includes Voice Message playback and no legal citations button.
 */
function SaulBubble({ message, onSpeak, isSpeakingThis, isLoadingThis }) {
  return (
    <div className="flex items-start gap-3 group saul-message-enter">
      {/* Avatar */}
      <div className="flex-shrink-0 w-8 h-8 rounded-full overflow-hidden border border-gold/45 shadow-sm shadow-gold/20 group-hover:border-gold/80 group-hover:shadow-gold/35 transition-all flex items-center justify-center mt-1 bg-dark">
        <img src="/saul-avatar.jpg" alt="Saul" className="w-full h-full object-cover" />
      </div>

      <div className="flex-1 max-w-[90%] md:max-w-[80%]">
        <SpotlightCard
          className={`rounded-2xl rounded-tl-sm px-4 md:px-5 py-3.5 md:py-4 border shadow-md shadow-black/30 ${
            message.error
              ? 'bg-rose-950/25 border-rose-800/45 text-rose-200'
              : 'bg-dark-card/90 border-white/10 hover:border-gold/25 text-slate-100'
          }`}
        >
          {/* Markdown answer */}
          <div className="prose prose-invert prose-sm max-w-none text-slate-200 leading-relaxed space-y-3 prose-p:my-2 prose-headings:text-gold prose-strong:text-slate-100 prose-ul:my-2 prose-li:my-0.5">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
          </div>

          {/* Voice Message Audio Player Action */}
          {!message.error && !message.isStreaming && message.content && (
            <div className="mt-4 pt-3 border-t border-white/5 flex flex-wrap items-center justify-between gap-2">
              <MagneticButton
                type="button"
                strength={3}
                onClick={() => onSpeak && onSpeak(message.content, message.id)}
                aria-label={
                  isLoadingThis
                    ? 'Loading Saul voice note'
                    : isSpeakingThis
                    ? 'Stop voice message'
                    : 'Listen to Saul read this message aloud'
                }
                aria-pressed={isSpeakingThis}
                className={`inline-flex items-center gap-2 text-xs font-medium px-3 py-1.5 rounded-xl border cursor-pointer ${
                  isLoadingThis
                    ? 'bg-gold/15 text-gold border-gold/40 shadow-sm shadow-gold/10'
                    : isSpeakingThis
                    ? 'bg-gold/20 text-gold border-gold/45 shadow-sm shadow-gold/25'
                    : 'bg-white/5 text-slate-300 border-white/10 hover:border-gold/35 hover:text-gold hover:bg-gold/5'
                }`}
                title={
                  isLoadingThis
                    ? 'Loading voice note...'
                    : isSpeakingThis
                    ? 'Stop voice message'
                    : 'Listen to Saul read this message aloud'
                }
              >
                {isLoadingThis ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 text-gold animate-spin" />
                    <span className="italic">Saul is preparing voice note…</span>
                  </>
                ) : isSpeakingThis ? (
                  <>
                    <Square className="w-3.5 h-3.5 text-gold fill-gold" />
                    <span>Stop Voice Note</span>
                    {/* Animated sound wave bars */}
                    <div className="flex items-center gap-0.5 h-3 ml-1" aria-hidden="true">
                      <span className="w-0.5 bg-gold rounded-full soundwave-bar" style={{ animationDelay: '0ms' }} />
                      <span className="w-0.5 bg-gold rounded-full soundwave-bar" style={{ animationDelay: '200ms' }} />
                      <span className="w-0.5 bg-gold rounded-full soundwave-bar" style={{ animationDelay: '400ms' }} />
                      <span className="w-0.5 bg-gold rounded-full soundwave-bar" style={{ animationDelay: '100ms' }} />
                    </div>
                  </>
                ) : (
                  <>
                    <Volume2 className="w-3.5 h-3.5 text-gold" />
                    <span>Listen (Voice Note)</span>
                  </>
                )}
              </MagneticButton>

              {message.cached && (
                <span
                  className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20"
                  title={
                    message.cacheScore
                      ? `Served from semantic cache (${Math.round(message.cacheScore * 100)}% match)`
                      : 'Served from semantic cache'
                  }
                >
                  <Zap className="w-3 h-3" />
                  <span>Instant Cache</span>
                </span>
              )}
            </div>
          )}
        </SpotlightCard>

        <span className="text-xs text-slate-500 mt-1 inline-block opacity-75 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100 transition-opacity">
          {formatTime(message.timestamp)}
        </span>
      </div>
    </div>
  );
}

export default function MessageBubble({ message, onSpeak, speakingId, loadingId }) {
  if (message.role === 'user') {
    return <UserBubble message={message} />;
  }
  return (
    <SaulBubble
      message={message}
      onSpeak={onSpeak}
      isSpeakingThis={speakingId === message.id}
      isLoadingThis={loadingId === message.id}
    />
  );
}
