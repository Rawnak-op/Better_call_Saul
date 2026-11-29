import { MessageSquare, Plus, Trash2, Clock, LogIn, LogOut, User, Compass, Camera, ArrowUpRight } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { SpotlightCard, MagneticButton } from '../UI/InteractivePrimitives';

const QUICK_PLAYBOOKS = [
  {
    icon: '🛡️',
    title: 'Police Summons / Sec 41A',
    desc: 'What to do when called to the police station',
    prompt: 'I received a call/summons from the police to appear at the station under Section 41A. How do I protect myself from arbitrary arrest and what are my legal rights?',
  },
  {
    icon: '⚖️',
    title: 'Anticipatory Bail Roadmap',
    desc: 'Pre-arrest protection grounds & process',
    prompt: 'I fear someone is going to file a false FIR against me. Explain the step-by-step roadmap to secure Anticipatory Bail before the Sessions Court or High Court.',
  },
  {
    icon: '📱',
    title: 'Electronic Evidence (Sec 65B)',
    desc: 'Admissibility of WhatsApp & CCTV',
    prompt: 'I have WhatsApp chats, call recordings, and photos as proof. How do I make electronic evidence legally admissible in court under Section 65B of the Evidence Act / BSA?',
  },
  {
    icon: '🤝',
    title: 'Compounding & FIR Quashing',
    desc: 'Settling disputes & Section 482 petitions',
    prompt: 'Can this criminal offense be settled out of court? Explain the procedure for compounding under Section 320 or filing an FIR quashing petition before the High Court.',
  },
];

export default function Sidebar({
  sessions = [],
  activeSessionId,
  onSelectSession,
  onNewSession,
  onDeleteSession,
  onSelectPlaybook,
}) {
  const { user, isAuthenticated, isGuest, setIsAuthModalOpen, logout } = useAuth();

  return (
    <aside
      aria-label="Case navigation and defense playbooks"
      className="flex flex-col h-full bg-dark-surface/95 backdrop-blur-xl border-r border-gold/10 w-full overflow-hidden shadow-2xl shadow-black/40"
    >
      {/* ── Branding ───────────────────────────────────────── */}
      <div className="flex-shrink-0 px-5 py-5 border-b border-white/5 relative">
        <div className="flex items-center gap-3 group">
          <div className="w-10 h-10 rounded-xl overflow-hidden border border-gold/45 shadow-lg shadow-gold/15 group-hover:shadow-gold/30 group-hover:border-gold/80 transition-all duration-300 flex-shrink-0 bg-dark">
            <img src="/saul-avatar.jpg" alt="Saul Goodman" className="w-full h-full object-cover" />
          </div>
          <div>
            <h2 className="text-xl font-black text-gold tracking-widest leading-none drop-shadow-[0_0_12px_rgba(212,168,67,0.22)]">
              SAUL
            </h2>
            <p className="text-[11px] text-slate-400 mt-0.5 tracking-wide">CRIMINAL DEFENSE STRATEGIST</p>
          </div>
        </div>
      </div>

      {/* ── User Status / Sign In Pill ─────────────────────── */}
      <div className="px-4 pt-3.5 pb-1">
        {isAuthenticated && !isGuest ? (
          <SpotlightCard className="flex items-center justify-between p-2.5 rounded-xl bg-dark-card/90 border border-white/10 hover:border-gold/30 text-xs">
            <div className="flex items-center gap-2.5 min-w-0">
              {user.avatar ? (
                <img src={user.avatar} alt="Profile" className="w-7 h-7 rounded-full object-cover border border-gold/40" />
              ) : (
                <div className="w-7 h-7 rounded-full bg-gold/20 text-gold flex items-center justify-center font-bold text-xs border border-gold/30">
                  {user.name?.[0]?.toUpperCase() || 'U'}
                </div>
              )}
              <div className="min-w-0">
                <p className="font-semibold text-slate-200 truncate">{user.name}</p>
                <p className="text-[10px] text-slate-500 truncate">{user.email || 'Verified Client'}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={logout}
              className="p-1.5 text-slate-400 hover:text-rose-400 rounded-lg hover:bg-white/5 transition-colors"
              title="Sign Out"
              aria-label="Sign out"
            >
              <LogOut className="w-3.5 h-3.5" />
            </button>
          </SpotlightCard>
        ) : (
          <SpotlightCard className="flex items-center justify-between p-2.5 rounded-xl bg-gold/5 border border-gold/20 hover:border-gold/40 text-xs">
            <div className="flex items-center gap-2.5">
              <div className="w-7 h-7 rounded-full bg-slate-800/90 text-slate-400 flex items-center justify-center border border-white/10">
                <User className="w-3.5 h-3.5" />
              </div>
              <div>
                <p className="font-medium text-slate-200">Guest Client</p>
                <p className="text-[10px] text-slate-500">Unsaved sessions</p>
              </div>
            </div>
            <MagneticButton
              type="button"
              sheen
              strength={3}
              onClick={() => setIsAuthModalOpen(true)}
              aria-label="Sign in to save consultations"
              className="flex items-center gap-1 px-2.5 py-1.5 bg-gold hover:bg-gold-light text-dark font-bold text-[11px] rounded-lg shadow-sm shadow-gold/25 hover:shadow-gold/45 cursor-pointer"
            >
              <LogIn className="w-3 h-3" />
              <span>Sign In</span>
            </MagneticButton>
          </SpotlightCard>
        )}
      </div>

      {/* ── New Consultation Action Button ─────────────────── */}
      <div className="px-4 py-2.5">
        <MagneticButton
          type="button"
          sheen
          strength={4}
          onClick={onNewSession}
          aria-label="Start a new legal consultation"
          className="group w-full flex items-center justify-center gap-2 px-4 py-2.5 bg-gold/15 hover:bg-gold/25 border border-gold/35 hover:border-gold/60 text-gold text-xs font-semibold rounded-xl shadow-sm shadow-gold/10 hover:shadow-gold/25 cursor-pointer"
        >
          <Plus className="w-4 h-4 transition-transform duration-200 group-hover:rotate-90" />
          <span>New Consultation</span>
        </MagneticButton>
      </div>

      {/* ── Scrollable Body ────────────────────────────────── */}
      <div className="flex-1 overflow-y-auto px-4 py-2 space-y-5">
        {/* Section 1: Recent Consultations */}
        <section aria-labelledby="recent-consultations-heading">
          <div className="flex items-center gap-2 mb-2 px-1">
            <Clock className="w-3.5 h-3.5 text-slate-500" />
            <h3
              id="recent-consultations-heading"
              className="text-[11px] font-semibold text-slate-400 uppercase tracking-widest"
            >
              Recent Consultations
            </h3>
          </div>

          {sessions.length === 0 ? (
            <div className="px-3 py-3.5 text-center border border-dashed border-white/10 rounded-xl bg-dark/25">
              <p className="text-xs text-slate-500">No active cases</p>
              <p className="text-[10px] text-slate-600 mt-0.5">Start a chat or select a strategy below</p>
            </div>
          ) : (
            <div className="space-y-1.5">
              {sessions.map((sess) => {
                const isActive = sess.id === activeSessionId;
                const label = sess.title || 'Legal Consultation';
                return (
                  <SpotlightCard
                    key={sess.id}
                    className={`group flex items-center justify-between rounded-xl text-xs border transition-all ${
                      isActive
                        ? 'bg-gold/15 text-gold border-gold/35 font-medium shadow-sm shadow-gold/10'
                        : 'bg-dark-card/35 text-slate-300 hover:bg-dark-card/75 border-white/5 hover:border-gold/25'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onSelectSession(sess.id)}
                      aria-current={isActive ? 'true' : undefined}
                      className="flex items-center gap-2.5 min-w-0 flex-1 px-3 py-2.5 text-left cursor-pointer rounded-l-xl"
                    >
                      <span
                        aria-hidden="true"
                        className={`w-1 h-4 rounded-full flex-shrink-0 transition-all ${
                          isActive ? 'bg-gold shadow-[0_0_8px_rgba(240,192,64,0.8)]' : 'bg-transparent group-hover:bg-gold/35'
                        }`}
                      />
                      <MessageSquare className={`w-3.5 h-3.5 flex-shrink-0 ${isActive ? 'text-gold' : 'text-slate-500 group-hover:text-gold/75 transition-colors'}`} />
                      <span className="truncate">{label}</span>
                    </button>

                    <button
                      type="button"
                      onClick={() => onDeleteSession(sess.id)}
                      className="opacity-70 md:opacity-0 md:group-hover:opacity-100 focus:opacity-100 p-2 mr-1 text-slate-500 hover:text-rose-400 rounded-lg hover:bg-white/5 transition-all cursor-pointer"
                      title="Delete consultation"
                      aria-label={`Delete consultation: ${label}`}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </SpotlightCard>
                );
              })}
            </div>
          )}
        </section>

        {/* Section 2: Defense Playbooks (1-Click Tactical Legal Guides) */}
        <section aria-labelledby="defense-playbooks-heading" className="pt-2 border-t border-white/5">
          <div className="flex items-center gap-2 mb-2.5 px-1">
            <Compass className="w-3.5 h-3.5 text-gold" />
            <h3
              id="defense-playbooks-heading"
              className="text-[11px] font-semibold text-slate-300 uppercase tracking-widest"
            >
              Defense Playbooks
            </h3>
          </div>

          <div className="space-y-2">
            {QUICK_PLAYBOOKS.map((pb, idx) => (
              <SpotlightCard
                key={idx}
                as="button"
                type="button"
                tilt
                maxTilt={2.5}
                onClick={() => onSelectPlaybook?.(pb.prompt)}
                aria-label={`Open playbook: ${pb.title}`}
                className="w-full text-left p-2.5 rounded-xl bg-dark-card/65 hover:bg-dark-card/95 border border-white/5 hover:border-gold/35 hover:shadow-lg hover:shadow-black/40 group cursor-pointer"
              >
                <div className="flex items-start gap-2.5">
                  <span
                    aria-hidden="true"
                    className="w-8 h-8 rounded-lg bg-gold/10 border border-gold/20 group-hover:border-gold/45 group-hover:bg-gold/15 flex items-center justify-center text-sm flex-shrink-0 transition-all duration-200 group-hover:scale-105"
                  >
                    {pb.icon}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-1">
                      <p className="text-xs font-semibold text-slate-200 group-hover:text-gold transition-colors truncate">
                        {pb.title}
                      </p>
                      <ArrowUpRight className="w-3.5 h-3.5 text-gold/0 group-hover:text-gold -translate-x-1 translate-y-1 group-hover:translate-x-0 group-hover:translate-y-0 transition-all duration-200 flex-shrink-0" />
                    </div>
                    <p className="text-[10px] text-slate-400 line-clamp-1 mt-0.5">
                      {pb.desc}
                    </p>
                  </div>
                </div>
              </SpotlightCard>
            ))}
          </div>
        </section>

        {/* Section 3: Evidence Submission Tips */}
        <section className="pt-2 border-t border-white/5">
          <SpotlightCard className="p-3 rounded-2xl bg-gold/5 border border-gold/20 hover:border-gold/35">
            <div className="flex items-center gap-2 text-gold text-xs font-bold mb-1.5">
              <Camera className="w-3.5 h-3.5" />
              <span>Evidence Analysis Mode</span>
            </div>
            <p className="text-[11px] text-slate-300 leading-relaxed">
              Attach photos or screenshots of FIR copies, notices, or WhatsApp chats for forensic legal analysis.
            </p>
          </SpotlightCard>
        </section>
      </div>

      {/* ── Footer Disclaimer ──────────────────────────────── */}
      <div className="flex-shrink-0 px-5 py-4 border-t border-white/5 bg-dark/40">
        <p className="text-[10px] text-slate-600 leading-relaxed text-center mb-2">
          ⚖️ For informational purposes only.
          <br />
          Not a substitute for professional legal advice.
        </p>
        <p className="text-[10px] text-slate-500/80 font-medium text-center">
          &copy; {new Date().getFullYear()} Rawnak Yadav
        </p>
      </div>
    </aside>
  );
}
