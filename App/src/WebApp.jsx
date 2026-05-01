/**
 * WebApp.jsx — Desktop/web layout for card-agent
 *
 * Not a scaled-up mobile app — a different product for a different context.
 * Multi-column layouts, visible nav, keyboard-friendly, breathing room.
 *
 * Shares hooks (useRecommendations, useTopCards) and components
 * (TrendChart, ProfileForm) with the mobile App.
 */

import { useState, useMemo, useEffect, createContext, useContext } from 'react';
import { UserCtx, useUser } from './UserContext.jsx';
import { useRecommendations, useTopCards, useSimulation, formatBonus, clearRecommendationCache } from './useRecommendations.js';
import { DataProvider, useData } from './DataContext.jsx';
import TrendChart from './TrendChart.jsx';
import ProfileForm from './ProfileForm.jsx';
import ModelPicker from './ModelPicker.jsx';
import { getStatus, triggerRefresh } from './api.js';

// ── Helpers ───────────────────────────────────────────────────────────

// Turn a cpp_source string from the API into a human-readable label.
// Goal: be honest about provenance. Most "overrides" are just the RRV copied
// into our card table — we attribute those to the RRV, not to manual curation.
// RRV itself is a conservative average of realistic redemptions per
// FrequentMiler — savvy redemptions can beat it; casual ones fall below it.
function cppSourceLabel(source) {
  if (!source) return '';
  if (source === 'cash') return 'Valuation: cash bonus (1:1)';
  if (source === 'nights') return 'Valuation: free nights (hotel RRV × typical point cap)';
  if (source === 'rrv:cashback') return 'Valuation: cashback @ 1.0¢';
  if (source.startsWith('rrv:')) {
    const program = source.slice(4);
    return `Valuation: FrequentMiler RRV for ${program} — conservative average; sweet-spot redemptions can beat this`;
  }
  if (source.startsWith('curated_adj:')) {
    const [, program, rrvStr] = source.split(':');
    return `Valuation: hand-adjusted for ${program} (FrequentMiler RRV is ${rrvStr}¢ — we deviate deliberately)`;
  }
  if (source === 'curated') return 'Valuation: manual override (no matching FrequentMiler RRV program)';
  if (source.startsWith('rrv_fallback:')) {
    const cat = source.split(':')[1];
    const pretty = cat.replace(/unknown_/, '').replace(/_/g, ' ');
    return `Valuation: RRV fallback estimate (${pretty}) — no program match`;
  }
  // Legacy sources (old cached data)
  if (source.startsWith('card_family:')) {
    return `Valuation: ${source.split(':')[1]} program rate`;
  }
  if (source.startsWith('issuer_default:')) {
    return `Valuation: ${source.split(':')[1]} issuer average`;
  }
  return `Valuation: ${source}`;
}

// ── Typography ────────────────────────────────────────────────────────
const fontMain = "'Satoshi', 'SF Pro Display', -apple-system, BlinkMacSystemFont, sans-serif";
const fontMono = "'JetBrains Mono', ui-monospace, monospace";

// ── Theme ─────────────────────────────────────────────────────────────
const themes = {
  dark: {
    bg: '#0b0b12',
    panel: '#16161f',
    panelSubtle: '#1c1c28',
    border: 'rgba(255,255,255,0.08)',
    borderSoft: 'rgba(255,255,255,0.04)',
    text: '#f5f5fa',
    textSec: '#b0b0c4',
    textTer: '#7a7a96',
    accent: '#6ee7b7',
    accentDim: 'rgba(110,231,183,0.14)',
    accentGlow: 'rgba(110,231,183,0.28)',
    gradAccent: 'linear-gradient(135deg,#6ee7b7,#34d399)',
    red: '#f87171', gold: '#fbbf24', blue: '#60a5fa', purple: '#a78bfa', orange: '#fb923c',
    navBg: 'rgba(12,12,20,0.85)',
    shimmerSub: 'rgba(255,255,255,0.04)',
    shimmer: 'rgba(255,255,255,0.09)',
  },
  light: {
    bg: '#f8f7f4',
    panel: '#ffffff',
    panelSubtle: '#f0efec',
    border: 'rgba(0,0,0,0.08)',
    borderSoft: 'rgba(0,0,0,0.04)',
    text: '#0f1014',
    textSec: '#4a4a62',
    textTer: '#8888a0',
    accent: '#0f766e',
    accentDim: 'rgba(15,118,110,0.08)',
    accentGlow: 'rgba(15,118,110,0.18)',
    gradAccent: 'linear-gradient(135deg,#0f766e,#0d9488)',
    red: '#dc2626', gold: '#b45309', blue: '#2563eb', purple: '#7c3aed', orange: '#ea580c',
    navBg: 'rgba(248,247,244,0.85)',
    shimmerSub: 'rgba(0,0,0,0.03)',
    shimmer: 'rgba(0,0,0,0.06)',
  },
};

// ── Reusable panel ────────────────────────────────────────────────────
function Panel({ children, style, onClick, glow = false, padding = 24 }) {
  const T = useTheme();
  return (
    <div
      onClick={onClick}
      style={{
        background: T.panel,
        border: `1px solid ${T.border}`,
        borderRadius: 16,
        padding,
        cursor: onClick ? 'pointer' : 'default',
        boxShadow: glow ? `0 8px 40px ${T.accentGlow}` : '0 1px 3px rgba(0,0,0,0.03)',
        transition: 'box-shadow 0.2s, transform 0.2s',
        ...style,
      }}>
      {children}
    </div>
  );
}

// ── Theme context ─────────────────────────────────────────────────────
const ThemeCtx = createContext(themes.light);
const useTheme = () => useContext(ThemeCtx);

// ── Root ──────────────────────────────────────────────────────────────
export default function WebAppRoot() {
  // NO inner UserProvider — main.jsx already provides UserContext outside
  // OnboardingGate. A second provider here would create an isolated state
  // tree: Onboarding would setUser on the outer provider, and WebAppInner
  // would read from the inner one, so finishing onboarding never updated the app.
  return (
    <><WebAppInner /></>
  );
}

function WebAppInner() {
  const [tab, setTab] = useState('home');
  const [isDark, setIsDark] = useState(false);
  const T = isDark ? themes.dark : themes.light;

  return (
    <ThemeCtx.Provider value={T}>
      <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600;700&display=swap" />
      <link rel="stylesheet" href="https://api.fontshare.com/v2/css?f[]=satoshi@400,500,600,700,900&display=swap" />
      <style>{`
        * { box-sizing: border-box; }
        html, body, #root { margin: 0; padding: 0; background: ${T.bg}; min-height: 100vh; }
        body { font-family: ${fontMain}; color: ${T.text}; }
        @keyframes pulse { 0%, 100% { opacity: 0.3; } 50% { opacity: 1; } }
        @keyframes shimmer { 0% { background-position: -200% 0; } 100% { background-position: 200% 0; } }
        @keyframes fadeIn { from { opacity: 0; transform: translateY(4px); } to { opacity: 1; transform: translateY(0); } }
        a { color: inherit; text-decoration: none; }
        input, button, textarea, select { font-family: inherit; }
      `}</style>

      {/* DataProvider hoists the three expensive hooks (useRecommendations,
          useTopCards, useSimulation) above the tab boundary. Tab switches
          no longer unmount the hooks — they just re-render screens that
          read from the shared React state. Network fires only when the
          user profile / query / model changes. */}
      <DataProvider>
        <div style={{ minHeight: '100vh', background: T.bg, color: T.text, fontFamily: fontMain }}>
          <TopNav tab={tab} setTab={setTab} isDark={isDark} setIsDark={setIsDark} />

          <main style={{ maxWidth: 1280, margin: '0 auto', padding: '32px 32px 96px', animation: 'fadeIn 0.3s ease-out' }}>
            {tab === 'home' && <HomeWeb setTab={setTab} />}
            {tab === 'next' && <NextCardWeb setTab={setTab} />}
            {tab === 'cards' && <MyCardsWeb setTab={setTab} />}
            {tab === 'remind' && <RemindersWeb />}
            {tab === 'profile' && <ProfileWeb onSubmit={(p, q) => { setTab('next'); }} />}
          </main>
        </div>
      </DataProvider>
    </ThemeCtx.Provider>
  );
}

// ── Top nav ───────────────────────────────────────────────────────────
function TopNav({ tab, setTab, isDark, setIsDark }) {
  const T = useTheme();
  const tabs = [
    { id: 'home', label: 'Home' },
    { id: 'next', label: 'Next Card' },
    { id: 'cards', label: 'My Cards' },
    { id: 'remind', label: 'Reminders' },
    { id: 'profile', label: 'Profile' },
  ];
  return (
    <nav style={{
      position: 'sticky', top: 0, zIndex: 50,
      backdropFilter: 'blur(16px)', WebkitBackdropFilter: 'blur(16px)',
      background: T.navBg, borderBottom: `1px solid ${T.border}`,
      padding: '14px 32px',
    }}>
      <div style={{ maxWidth: 1280, margin: '0 auto', display: 'flex', alignItems: 'center', gap: 32 }}>
        {/* Logo */}
        <div onClick={() => setTab('home')} style={{ cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 10 }}>
          <div style={{
            width: 32, height: 32, borderRadius: 8,
            background: T.gradAccent, display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: isDark ? T.bg : '#fff', fontWeight: 900, fontSize: 16, fontFamily: fontMono,
          }}>C</div>
          <div style={{ fontWeight: 700, fontSize: 17, letterSpacing: '-0.01em' }}>
            card-agent
          </div>
        </div>

        {/* Tabs */}
        <div style={{ display: 'flex', gap: 4 }}>
          {tabs.map((t) => (
            <div
              key={t.id}
              onClick={() => setTab(t.id)}
              style={{
                cursor: 'pointer', padding: '8px 14px', borderRadius: 8,
                fontSize: 14, fontWeight: 600,
                color: tab === t.id ? T.accent : T.textSec,
                background: tab === t.id ? T.accentDim : 'transparent',
                transition: 'all 0.15s',
              }}
              onMouseEnter={(e) => { if (tab !== t.id) e.currentTarget.style.background = T.shimmerSub; }}
              onMouseLeave={(e) => { if (tab !== t.id) e.currentTarget.style.background = 'transparent'; }}>
              {t.label}
            </div>
          ))}
        </div>

        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 12 }}>
          <SetupButton T={T} />
          <ModelPicker T={T} compact />
          <DataFreshness T={T} />
          <div
            onClick={() => setIsDark(!isDark)}
            style={{
              cursor: 'pointer', padding: '6px 12px', borderRadius: 20,
              border: `1px solid ${T.border}`, background: T.shimmerSub,
              fontSize: 11, fontWeight: 600, fontFamily: fontMono,
              letterSpacing: '0.06em', color: T.textSec, textTransform: 'uppercase',
            }}>
            {isDark ? '☾ Dark' : '☀ Light'}
          </div>
          <div
            onClick={() => setTab('profile')}
            style={{
              cursor: 'pointer', width: 34, height: 34, borderRadius: '50%',
              background: T.gradAccent, display: 'flex', alignItems: 'center', justifyContent: 'center',
              color: isDark ? T.bg : '#fff', fontWeight: 700, fontSize: 14,
            }}>
            <UserInitial />
          </div>
        </div>
      </div>
    </nav>
  );
}

function UserInitial() {
  const { user } = useUser();
  return <>{(user?.name || 'U')[0].toUpperCase()}</>;
}

function WhyNotPanel({ T, filteredOut }) {
  // Group by reason so the user sees counts at a glance. Tapping expands.
  const [open, setOpen] = useState(false);
  const groups = useMemo(() => {
    const g = {};
    for (const row of filteredOut) {
      const r = row.reason || 'other';
      (g[r] = g[r] || []).push(row);
    }
    return g;
  }, [filteredOut]);
  const labels = {
    already_held: { icon: '✓', title: 'Already in your wallet', note: "We don't recommend cards you already hold — no repeat bonus." },
    business_card_no_business: { icon: '💼', title: 'Business cards (you said no business)', note: "Toggle Setup → Business step to change." },
    over_fee_budget: { icon: '💰', title: 'Over your annual-fee budget', note: "Raise the cap in Setup → Preferences to see these." },
    constraint_violation: { icon: '⛔', title: 'Filtered by hard rules', note: '5/24, lifetime language, credit score, min-spend infeasibility, or issuer velocity limits blocked these.' },
    other: { icon: '•', title: 'Other', note: '' },
  };
  const total = filteredOut.length;
  return (
    <div style={{ marginTop: 20, borderTop: `1px solid ${T.borderSoft}`, paddingTop: 16 }}>
      <div
        onClick={() => setOpen(!open)}
        style={{
          cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 10,
          padding: '10px 12px', borderRadius: 10,
          background: open ? T.shimmerSub : 'transparent',
          transition: 'background 0.15s',
        }}>
        <div style={{ fontSize: 11, fontWeight: 700, fontFamily: fontMono, letterSpacing: '0.08em', color: T.textSec, textTransform: 'uppercase' }}>
          {open ? '▼' : '▶'} Why not these? ({total} cards filtered)
        </div>
        <div style={{ fontSize: 11, color: T.textTer, marginLeft: 'auto' }}>
          {Object.entries(groups).map(([r, rows]) => `${labels[r]?.icon || '•'} ${rows.length}`).join('  ')}
        </div>
      </div>
      {open && (
        <div style={{ marginTop: 10, display: 'grid', gap: 12 }}>
          {Object.entries(groups).map(([reason, rows]) => (
            <div key={reason} style={{ padding: '12px 14px', borderRadius: 10, background: T.panel, border: `1px solid ${T.borderSoft}` }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                <span style={{ fontSize: 14 }}>{labels[reason]?.icon}</span>
                <div style={{ fontSize: 13, fontWeight: 700, color: T.text }}>
                  {labels[reason]?.title || reason}
                </div>
                <div style={{ fontSize: 11, color: T.textTer, marginLeft: 'auto', fontFamily: fontMono }}>
                  {rows.length} card{rows.length === 1 ? '' : 's'}
                </div>
              </div>
              {labels[reason]?.note && (
                <div style={{ fontSize: 11, color: T.textTer, marginBottom: 8, fontStyle: 'italic' }}>
                  {labels[reason].note}
                </div>
              )}
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {rows.slice(0, 20).map((row) => (
                  <div
                    key={row.card_id}
                    title={row.detail || ''}
                    style={{
                      fontSize: 11, fontFamily: fontMono,
                      padding: '4px 8px', borderRadius: 6,
                      background: T.shimmerSub, color: T.textSec,
                      border: `1px solid ${T.borderSoft}`,
                    }}>
                    {row.card_name}
                  </div>
                ))}
                {rows.length > 20 && (
                  <div style={{ fontSize: 11, color: T.textTer, alignSelf: 'center', fontFamily: fontMono }}>
                    +{rows.length - 20} more
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function SetupButton({ T }) {
  // Opens the onboarding walkthrough. On finish, Onboarding.finish() calls
  // setUser(draft) and marks STORAGE_DONE_KEY — so every hook that reads
  // `user` from UserContext re-runs automatically, and the new profile is
  // persisted to localStorage. No extra wiring needed here.
  const [hover, setHover] = useState(false);
  const restart = () => {
    const hasProfile = (() => {
      try {
        const raw = localStorage.getItem('card-agent-user-profile');
        const u = raw ? JSON.parse(raw) : null;
        return u && (u.name || Object.keys(u.monthly_spend || {}).length || (u.held_cards || []).length);
      } catch (_) { return false; }
    })();
    if (hasProfile && !window.confirm('Walk through setup again? Your current profile will be loaded as the starting point — you can change anything and hit Finish to save.')) {
      return;
    }
    if (typeof window !== 'undefined' && window.__cardAgentRestartOnboarding) {
      window.__cardAgentRestartOnboarding();
    }
  };
  return (
    <div
      onClick={restart}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      title="Walk through the guided setup again"
      style={{
        cursor: 'pointer',
        display: 'flex', alignItems: 'center', gap: 6,
        padding: '6px 12px', borderRadius: 20,
        border: `1px solid ${hover ? T.accent : T.border}`,
        background: hover ? T.accentDim : T.shimmerSub,
        fontSize: 11, fontWeight: 600, fontFamily: fontMono,
        letterSpacing: '0.06em', color: hover ? T.accent : T.textSec,
        textTransform: 'uppercase', transition: 'all 0.15s',
      }}>
      <span style={{ fontSize: 13, lineHeight: 1 }}>↻</span> Setup
    </div>
  );
}

function DataFreshness({ T }) {
  const [status, setStatus] = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    getStatus().then(setStatus).catch(() => setStatus(null));
  }, [tick]);

  // Re-render every minute to keep "X ago" accurate
  useEffect(() => {
    const timer = setInterval(() => setTick((t) => t + 1), 60000);
    return () => clearInterval(timer);
  }, []);

  const handleRefresh = async () => {
    if (refreshing) return;
    setRefreshing(true);
    try {
      await triggerRefresh();
      setTick((t) => t + 1);  // re-fetch status
    } catch (_) {}
    setRefreshing(false);
  };

  if (!status) {
    return (
      <div style={{ padding: '6px 10px', fontSize: 10, color: T.textTer, fontFamily: fontMono }}>
        …
      </div>
    );
  }

  const lr = status.last_refresh;
  let label = 'Never refreshed';
  let subtitle = 'Run refresh to fetch latest';
  if (lr?.finished_at) {
    const when = new Date(lr.finished_at);
    const minsAgo = Math.round((Date.now() - when.getTime()) / 60000);
    if (minsAgo < 2) label = 'Just now';
    else if (minsAgo < 60) label = `${minsAgo}m ago`;
    else if (minsAgo < 24 * 60) label = `${Math.round(minsAgo / 60)}h ago`;
    else label = `${Math.round(minsAgo / (24 * 60))}d ago`;
    subtitle = `${status.num_cards} cards · ${status.num_trends_tracked} trends`;
  }

  return (
    <div
      onClick={handleRefresh}
      title={`Click to refresh now. ${subtitle}`}
      style={{
        cursor: refreshing ? 'wait' : 'pointer',
        padding: '6px 12px', borderRadius: 20,
        border: `1px solid ${T.border}`, background: T.shimmerSub,
        fontSize: 11, fontFamily: fontMono, color: T.textSec,
        display: 'flex', alignItems: 'center', gap: 6,
      }}>
      <div style={{
        width: 6, height: 6, borderRadius: '50%',
        background: lr?.success ? T.accent : T.red,
        animation: refreshing ? 'pulse 1.2s ease-in-out infinite' : 'none',
      }}/>
      <span>{refreshing ? 'Refreshing…' : `Data ${label}`}</span>
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// HOME
// ──────────────────────────────────────────────────────────────────────
function HomeWeb({ setTab }) {
  const T = useTheme();
  // Read from DataProvider — no fresh fetches on tab switch
  const { rec, sim } = useData();
  const { user } = useUser();  // still need user.monthly_spend / user.name for hero
  const { fullResponse, loading } = rec;
  const wallet = fullResponse?.wallet_snapshot;
  const bestCard = fullResponse?.best_card;
  const path = sim?.simulation?.optimal_path || [];

  const totalSpend = wallet?.total_monthly_spend || Object.values(user.monthly_spend || {}).reduce((a, b) => a + (b || 0), 0);
  const totalEv = path.length > 0 ? path[path.length - 1].cumulative_ev : null;
  const name = user?.name || 'there';

  return (
    <div>
      {/* Hero */}
      <div style={{ marginBottom: 32, animation: 'fadeIn 0.3s ease-out' }}>
        <div style={{ fontSize: 12, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.15em', marginBottom: 12 }}>
          {new Date().toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' })}
          {loading && <span style={{ marginLeft: 12, color: T.accent }}>● LOADING</span>}
          {!loading && fullResponse && <span style={{ marginLeft: 12, color: T.accent }}>● LIVE</span>}
        </div>
        <h1 style={{ fontSize: 48, fontWeight: 900, margin: 0, letterSpacing: '-0.04em', lineHeight: 1.05 }}>
          Hi {name}.
        </h1>
        <div style={{ fontSize: 24, color: T.textSec, marginTop: 8, fontWeight: 500, letterSpacing: '-0.01em' }}>
          {loading
            ? 'Finding your best next card…'
            : bestCard
              ? <>Your best card right now: <span style={{ color: T.accent, fontWeight: 700 }}>{bestCard.card_name}</span></>
              : 'Set up your profile to get personalized recommendations.'}
        </div>
      </div>

      {/* 3-column grid */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 20, marginBottom: 32 }}>
        <StatCard T={T} label="5/24 Status" value={wallet?.chase_524_status?.split(' — ')[0] || '0/24'} sub={wallet?.chase_524_status?.split(' — ')[1] || '5 slots open'} />
        <StatCard T={T} label="Monthly Spend" value={`$${Math.round(totalSpend).toLocaleString()}`} sub="per month" />
        <StatCard T={T} label="Optimal 6-mo EV" value={totalEv != null ? `$${Math.round(totalEv).toLocaleString()}` : '—'} sub="total first-year value" accent />
      </div>

      {/* 2-col: recommendation + profile summary */}
      <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: 20, marginBottom: 32 }}>
        <Panel style={{ padding: 28 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 16 }}>
            <div>
              <div style={{ fontSize: 12, fontWeight: 600, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.12em' }}>
                Top Recommendation
              </div>
              <div style={{ fontSize: 28, fontWeight: 800, color: T.text, marginTop: 6, letterSpacing: '-0.02em' }}>
                {bestCard?.card_name || (loading ? '—' : 'No valid cards')}
              </div>
              <div style={{ fontSize: 14, color: T.textSec, marginTop: 6, lineHeight: 1.5 }}>
                {bestCard?.rationale || 'Complete your profile to get a personalized recommendation.'}
              </div>
            </div>
            {bestCard && (
              <div style={{ textAlign: 'right' }}>
                <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, letterSpacing: '0.12em' }}>FIRST-YEAR EV</div>
                <div style={{ fontSize: 32, fontWeight: 900, color: T.accent, fontFamily: fontMono, fontVariantNumeric: 'tabular-nums', marginTop: 2 }}>
                  ${Math.round(bestCard.net_ev || 0).toLocaleString()}
                </div>
              </div>
            )}
          </div>

          {bestCard && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 12, marginTop: 20, padding: '16px 0', borderTop: `1px solid ${T.border}` }}>
              {[
                ['BONUS', formatBonus(bestCard, 'short')],
                ['ANNUAL FEE', bestCard.annual_fee ? `$${bestCard.annual_fee.toFixed(0)}` : '$0'],
                ['MIN SPEND', bestCard.min_spend ? `$${(bestCard.min_spend / 1000).toFixed(0)}K / ${bestCard.min_spend_months || 3}mo` : 'None'],
              ].map(([l, v], i) => (
                <div key={i}>
                  <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, letterSpacing: '0.1em' }}>{l}</div>
                  <div style={{ fontSize: 18, fontWeight: 700, marginTop: 4 }}>{v}</div>
                </div>
              ))}
            </div>
          )}

          {bestCard && (
            <div
              onClick={() => setTab('next')}
              style={{
                marginTop: 20, padding: '12px 20px', borderRadius: 10,
                background: T.gradAccent, color: T.bg === '#f8f7f4' ? '#fff' : T.bg,
                fontWeight: 700, fontSize: 14, cursor: 'pointer',
                display: 'inline-flex', alignItems: 'center', gap: 8,
              }}>
              See full ranking & trend history →
            </div>
          )}
        </Panel>

        {/* Profile summary */}
        <Panel>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.1em' }}>Profile</div>
            <div onClick={() => setTab('profile')} style={{ cursor: 'pointer', fontSize: 12, color: T.accent, fontWeight: 600 }}>Edit</div>
          </div>
          {[
            ['Credit score', user.credit_score_known === false ? '—' : user.credit_score],
            ['User type', (user.user_type || '—').replace(/^\w/, (c) => c.toUpperCase())],
            ['Goal', ({ travel: 'Travel', cashback: 'Cashback', both: 'Travel + Cashback' })[user.goal] || '—'],
            ['Cards held', `${user.held_cards?.length || 0}`],
            ['History', `${user.credit_history_years || 0} yr`],
            ['Annual income', user.annual_income ? `$${user.annual_income.toLocaleString()}` : '—'],
          ].map(([l, v], i) => (
            <div key={i} style={{ display: 'flex', justifyContent: 'space-between', padding: '8px 0', borderBottom: i < 5 ? `1px solid ${T.borderSoft}` : 'none' }}>
              <div style={{ fontSize: 13, color: T.textSec }}>{l}</div>
              <div style={{ fontSize: 13, fontWeight: 600 }}>{v}</div>
            </div>
          ))}
        </Panel>
      </div>

      {/* Optimal path timeline (horizontal) */}
      {path.length > 0 && (
        <Panel>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 16 }}>
            <div>
              <div style={{ fontSize: 12, fontWeight: 600, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.1em' }}>Optimal Multi-Card Plan</div>
              <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4, letterSpacing: '-0.01em' }}>
                {path.length} card{path.length > 1 ? 's' : ''} over the next {Math.max(...path.map((s) => s.month), 0) + 1} months
              </div>
            </div>
            <div onClick={() => setTab('next')} style={{ cursor: 'pointer', fontSize: 13, color: T.accent, fontWeight: 600 }}>See details →</div>
          </div>
          <div style={{ display: 'flex', gap: 0, alignItems: 'stretch', overflowX: 'auto' }}>
            {path.map((s, i) => (
              <div key={i} style={{ flex: 1, minWidth: 180, position: 'relative', paddingRight: i < path.length - 1 ? 24 : 0 }}>
                <div style={{ position: 'absolute', top: 22, left: 36, right: i < path.length - 1 ? 0 : 36, height: 2, background: `linear-gradient(90deg, ${T.accent}, ${T.accent}40)` }}/>
                <div style={{ position: 'relative', zIndex: 1 }}>
                  <div style={{ width: 48, height: 48, borderRadius: '50%', background: T.gradAccent, display: 'flex', alignItems: 'center', justifyContent: 'center', color: T.bg === '#f8f7f4' ? '#fff' : T.bg, fontWeight: 900, fontFamily: fontMono, fontSize: 14 }}>
                    {i + 1}
                  </div>
                  <div style={{ marginTop: 12, fontSize: 11, color: T.textTer, fontFamily: fontMono, letterSpacing: '0.1em' }}>
                    {s.month === 0 ? 'NOW' : `MONTH +${s.month}`}
                  </div>
                  <div style={{ fontSize: 15, fontWeight: 700, marginTop: 4, lineHeight: 1.3, maxWidth: 160 }}>
                    {s.card_name}
                  </div>
                  <div style={{ fontSize: 13, fontWeight: 700, color: T.accent, fontFamily: fontMono, marginTop: 4 }}>
                    {i === 0 ? `$${Math.round(s.cumulative_ev).toLocaleString()}` : `+$${Math.round(s.cumulative_ev - path[i-1].cumulative_ev).toLocaleString()}`}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </Panel>
      )}
    </div>
  );
}

function StatCard({ T, label, value, sub, accent }) {
  return (
    <Panel style={{ padding: 22 }}>
      <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.12em', fontWeight: 600 }}>
        {label}
      </div>
      <div style={{ fontSize: 32, fontWeight: 900, color: accent ? T.accent : T.text, marginTop: 8, letterSpacing: '-0.02em', fontVariantNumeric: 'tabular-nums' }}>
        {value}
      </div>
      {sub && <div style={{ fontSize: 13, color: T.textSec, marginTop: 4 }}>{sub}</div>}
    </Panel>
  );
}

// ──────────────────────────────────────────────────────────────────────
// NEXT CARD — 2/3 list + 1/3 pinned detail
// ──────────────────────────────────────────────────────────────────────
function NextCardWeb() {
  const T = useTheme();
  // Read from DataProvider — these fetches fired once at app shell mount
  // and stay in sync when the user profile / query / model / horizon change.
  const {
    rec, top, sim,
    simHorizonMonths: horizon,
    setSimHorizonMonths: setHorizon,
    forceFirstCardId,
    setForceFirstCardId,
  } = useData();
  const { fullResponse, loading: recLoading } = rec;
  const { cards: topCards, total, filteredOut, loading: topLoading } = top;
  const { simulation: simData, loading: simLoading } = sim;
  const [selectedId, setSelectedId] = useState(null);

  const llmCandidates = (fullResponse?.all_candidates || []).filter((c) => c.is_valid);
  // LLM candidates only carry {net_ev, rationale, warnings, trend} — merge in
  // structural fields from the rank row so the detail panel has full data.
  const rankById = useMemo(() => new Map(topCards.map((c) => [c.card_id, c])), [topCards]);
  // LLM-only list, sorted by net_ev descending. Simpler UX: no view toggle,
  // no all-EV fallback — the Planner's picks are the recommendation.
  const merged = useMemo(() => {
    return llmCandidates
      .map((c) => ({ ...(rankById.get(c.card_id) || {}), ...c, source: 'llm' }))
      .filter((c) => (c.net_ev || 0) > 0)
      .sort((a, b) => (b.net_ev || 0) - (a.net_ev || 0));
  }, [llmCandidates, rankById]);

  const selected = merged.find((c) => c.card_id === selectedId) || merged[0];

  const path = (simData?.optimal_path || []).filter((s) => s.month < horizon);
  const totalEv = path.length > 0 ? path[path.length - 1].cumulative_ev : null;

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 24 }}>
        <div>
          <h1 style={{ fontSize: 38, fontWeight: 900, margin: 0, letterSpacing: '-0.03em' }}>Next Card</h1>
          <div style={{ fontSize: 15, color: T.textSec, marginTop: 6 }}>
            {recLoading
              ? 'LLM planner is reasoning through your wallet…'
              : `${merged.length} personalized LLM pick${merged.length === 1 ? '' : 's'} · ranked by first-year expected value`}
          </div>
        </div>
        {/* Only show the "scoring" banner when we actually have no data to show
            AND a fetch is in flight. With caching, tab switches hit the cache
            instantly and this banner should never appear on return visits. */}
        {(recLoading || topLoading) && merged.length === 0 && (
          <div style={{ fontSize: 11, color: T.accent, fontFamily: fontMono, display: 'flex', alignItems: 'center', gap: 6 }}>
            <div style={{ width: 6, height: 6, borderRadius: '50%', background: T.accent, animation: 'pulse 1.2s ease-in-out infinite' }}/>
            SCORING WITH LLM + RAG
          </div>
        )}
      </div>

      {/* 2-col: list + detail */}
      <div style={{ display: 'grid', gridTemplateColumns: '1.4fr 1fr', gap: 20, alignItems: 'start' }}>
        {/* LEFT: Ranked list */}
        <div>
          {merged.map((c, i) => {
            const isSelected = selected?.card_id === c.card_id;
            return (
              <div
                key={c.card_id}
                onClick={() => {
                  setSelectedId(c.card_id);
                  // Clicking a card ALSO pins it as "today's choice" in
                  // the Multi-Card Plan below, triggering a fresh /simulate
                  // that recommends the next cards given this one at m+0.
                  setForceFirstCardId(c.card_id);
                }}
                style={{
                  marginBottom: 10,
                  background: isSelected ? T.accentDim : T.panel,
                  border: `1px solid ${isSelected ? T.accent + '60' : T.border}`,
                  borderRadius: 12,
                  padding: '14px 16px',
                  cursor: 'pointer',
                  display: 'flex',
                  // Top-align because every row now carries an inline reason
                  // below the card meta line (LLM rationale or synthetic EV reason).
                  alignItems: 'flex-start',
                  gap: 16,
                  transition: 'all 0.15s',
                  boxShadow: isSelected ? `0 0 0 3px ${T.accentDim}` : 'none',
                }}>
                <div style={{
                  width: 36, height: 36, borderRadius: 10, flexShrink: 0,
                  background: i === 0 ? T.gradAccent : T.shimmerSub,
                  color: i === 0 ? (T.bg === '#f8f7f4' ? '#fff' : T.bg) : T.textSec,
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  fontWeight: 900, fontFamily: fontMono, fontSize: 14,
                }}>#{i + 1}</div>

                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontSize: 15, fontWeight: 700, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.card_name}</div>
                  <div style={{ fontSize: 12, color: T.textTer, fontFamily: fontMono, marginTop: 2 }}>
                    {c.issuer} · ${c.annual_fee?.toFixed(0) || 0}/yr · {c.signup_bonus_points ? formatBonus(c, 'full') : 'no bonus'}
                  </div>
                  {/* Inline LLM rationale — all rows are LLM picks now. */}
                  {c.rationale && (
                    <div style={{
                      fontSize: 12, color: T.textSec, marginTop: 6, lineHeight: 1.5,
                      display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical',
                      overflow: 'hidden',
                    }}>
                      <span style={{ color: T.purple, fontWeight: 700, marginRight: 4, fontSize: 10, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.08em' }}>LLM:</span>
                      {c.rationale}
                    </div>
                  )}
                </div>

                {c.source === 'llm' && (
                  <div title="LLM-picked candidate" style={{ padding: '3px 8px', borderRadius: 6, background: `${T.purple}22`, color: T.purple, fontSize: 10, fontWeight: 700, fontFamily: fontMono, whiteSpace: 'nowrap' }}>
                    ● LLM
                  </div>
                )}
                {c.trend?.is_at_high && (
                  <div style={{ padding: '3px 8px', borderRadius: 6, background: `${T.accent}20`, color: T.accent, fontSize: 10, fontWeight: 700, fontFamily: fontMono, whiteSpace: 'nowrap' }}>
                    ★ HIGH
                  </div>
                )}

                <div style={{ textAlign: 'right', flexShrink: 0 }}>
                  <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, letterSpacing: '0.08em' }}>EV</div>
                  <div style={{ fontSize: 18, fontWeight: 900, color: T.accent, fontFamily: fontMono, fontVariantNumeric: 'tabular-nums' }}>
                    ${Math.round(c.net_ev || 0).toLocaleString()}
                  </div>
                </div>
              </div>
            );
          })}

          {/* Loading state — /recommend in flight */}
          {merged.length === 0 && recLoading && (
            <div style={{ padding: 32, textAlign: 'center', color: T.textTer, fontSize: 13 }}>
              <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                <div style={{ width: 6, height: 6, borderRadius: '50%', background: T.accent, animation: 'pulse 1.2s ease-in-out infinite' }}/>
                LLM is reasoning through your wallet… typically 8–15s.
              </div>
            </div>
          )}
          {/* Empty state — /recommend completed with 0 picks */}
          {merged.length === 0 && !recLoading && (
            <div style={{ padding: 32, textAlign: 'center', color: T.textTer, fontSize: 13 }}>
              {(() => {
                const status = fullResponse?.planner_status;
                const model = fullResponse?.model_used;
                if (status === 'no_api_key') {
                  return <>No API key configured for provider. Set <code>OPENAI_API_KEY</code> or <code>ANTHROPIC_API_KEY</code> on the server.</>;
                }
                if (status === 'parse_failed') {
                  return <>The model <b>{model || 'selected'}</b> returned an unparseable response. Try switching to <b>GPT-4o</b> in the model picker — it's been the most stable.</>;
                }
                return <>No LLM picks this run. The planner's candidates may have failed re-verification (lifetime language, 5/24, min-spend), or your profile may be empty. Try <b>Setup</b> in the top nav to re-run onboarding.</>;
              })()}
              <div
                onClick={() => { clearRecommendationCache(); window.location.reload(); }}
                style={{
                  marginTop: 16, display: 'inline-block',
                  cursor: 'pointer', padding: '8px 16px', borderRadius: 8,
                  fontSize: 12, fontWeight: 700, fontFamily: fontMono,
                  background: T.accent, color: T.bg === '#f8f7f4' ? '#fff' : T.bg,
                  letterSpacing: '0.06em',
                }}>
                ↻ Clear cache & retry
              </div>
            </div>
          )}

          {/* "Why not these?" collapsible — explains filtered-out cards */}
          {filteredOut && filteredOut.length > 0 && <WhyNotPanel T={T} filteredOut={filteredOut} />}
        </div>

        {/* RIGHT: Pinned detail */}
        {selected && (
          <div style={{ position: 'sticky', top: 88 }}>
            <Panel style={{ padding: 22 }}>
              <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.12em' }}>Details</div>
              <div style={{ fontSize: 22, fontWeight: 800, marginTop: 4, letterSpacing: '-0.01em', lineHeight: 1.2 }}>
                {selected.card_name}
              </div>
              <div style={{ fontSize: 13, color: T.textTer, fontFamily: fontMono, marginTop: 6 }}>
                {selected.issuer}
                {selected.source === 'llm' && <span style={{ color: T.accent, marginLeft: 8 }}>● LLM PICK</span>}
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14, marginTop: 18, padding: '16px 0', borderTop: `1px solid ${T.borderSoft}`, borderBottom: `1px solid ${T.borderSoft}` }}>
                {[
                  ['First-year EV', `$${Math.round(selected.net_ev || 0).toLocaleString()}`, T.accent],
                  ['Signup bonus', formatBonus(selected, 'full')],
                  ['Annual fee', selected.annual_fee ? `$${selected.annual_fee.toFixed(0)}` : '$0'],
                  ['Min spend', selected.min_spend ? `$${selected.min_spend.toLocaleString()} / ${selected.min_spend_months || 3}mo` : 'None'],
                ].map(([l, v, color], i) => (
                  <div key={i}>
                    <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, letterSpacing: '0.08em' }}>{l.toUpperCase()}</div>
                    <div style={{ fontSize: 16, fontWeight: 700, color: color || T.text, fontFamily: fontMono, fontVariantNumeric: 'tabular-nums', marginTop: 2 }}>{v}</div>
                  </div>
                ))}
              </div>

              {/* EV breakdown — show the math */}
              {selected.ev_breakdown && (
                <div style={{ marginTop: 16, padding: 14, borderRadius: 10, background: T.shimmerSub }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
                    <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.1em', fontWeight: 700 }}>How we get ${Math.round(selected.net_ev).toLocaleString()}</div>
                    <div style={{ fontSize: 10, fontWeight: 700, padding: '2px 8px', borderRadius: 4, fontFamily: fontMono,
                                  background: selected.ev_breakdown.data_quality === 'curated' ? `${T.accent}20` : `${T.gold}20`,
                                  color: selected.ev_breakdown.data_quality === 'curated' ? T.accent : T.gold }}>
                      {selected.ev_breakdown.data_quality === 'curated' ? '★ CURATED' : 'ESTIMATED'}
                    </div>
                  </div>

                  {/* Signup benefit valuation — format depends on bonus currency */}
                  <div style={{ fontSize: 12, fontFamily: fontMono, padding: '8px 10px', background: T.panel, borderRadius: 8, marginBottom: 8, lineHeight: 1.6 }}>
                    <div style={{ color: T.textTer, fontSize: 10, textTransform: 'uppercase', letterSpacing: '0.1em', marginBottom: 4 }}>SIGNUP BONUS VALUE</div>
                    <div style={{ color: T.text }}>
                      {(() => {
                        const n = selected.signup_bonus_points || 0;
                        const total = selected.ev_breakdown.bonus_value;
                        const cur = selected.signup_bonus_currency || 'points';
                        if (cur === 'nights' && n > 0) {
                          const per = total / n;
                          return (
                            <>
                              <span style={{ fontWeight: 700 }}>{n} free night{n > 1 ? 's' : ''}</span>
                              {' × ~$'}
                              <span style={{ fontWeight: 700, color: T.accent }}>{Math.round(per).toLocaleString()}</span>
                              {'/night = '}
                              <span style={{ fontWeight: 700 }}>${Math.round(total).toLocaleString()}</span>
                            </>
                          );
                        }
                        if (cur === '$') {
                          return <><span style={{ fontWeight: 700 }}>${Math.round(total).toLocaleString()}</span> cash bonus</>;
                        }
                        if (n > 0) {
                          return (
                            <>
                              <span style={{ fontWeight: 700 }}>{n.toLocaleString()}</span>
                              {' pts × '}
                              <span style={{ fontWeight: 700, color: T.accent }}>{selected.ev_breakdown.point_value_cpp.toFixed(2)}¢/pt</span>
                              {' = '}
                              <span style={{ fontWeight: 700 }}>${Math.round(total).toLocaleString()}</span>
                            </>
                          );
                        }
                        return <>Bonus: <span style={{ fontWeight: 700 }}>${Math.round(total).toLocaleString()}</span></>;
                      })()}
                    </div>
                    <div style={{ color: T.textTer, fontSize: 11, marginTop: 4 }}>
                      {(selected.signup_bonus_currency === 'nights')
                        ? `Valuation: typical redemption cap × FrequentMiler hotel RRV`
                        : cppSourceLabel(selected.ev_breakdown.cpp_source)}
                    </div>
                  </div>

                  <div style={{ fontSize: 13, fontFamily: fontMono, lineHeight: 1.8 }}>
                    {/* GUARANTEED portion: bonus + min-spend earn − fee. User gets this regardless. */}
                    <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.1em', marginBottom: 4 }}>Guaranteed (if approved + hit min-spend)</div>
                    <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                      <span style={{ color: T.textSec }}>Signup bonus value</span>
                      <span style={{ fontWeight: 700, color: T.accent }}>+${Math.round(selected.ev_breakdown.bonus_value).toLocaleString()}</span>
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                      <span style={{ color: T.textSec }}>Earn on min-spend requirement</span>
                      <span style={{ fontWeight: 700, color: T.blue }}>+${Math.round(selected.ev_breakdown.year1_earning).toLocaleString()}</span>
                    </div>
                    {selected.ev_breakdown.annual_fee > 0 && (
                      <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                        <span style={{ color: T.textSec }}>Annual fee</span>
                        <span style={{ fontWeight: 700, color: T.red }}>−${selected.ev_breakdown.annual_fee.toLocaleString()}</span>
                      </div>
                    )}
                    {/* Subtotal of the guaranteed portion */}
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 4, paddingTop: 4, borderTop: `1px dashed ${T.borderSoft}` }}>
                      <span style={{ color: T.text, fontWeight: 700 }}>Guaranteed subtotal</span>
                      <span style={{ fontWeight: 800, color: T.text }}>${Math.round(
                        (selected.ev_breakdown.bonus_value || 0)
                        + (selected.ev_breakdown.year1_earning || 0)
                        - (selected.ev_breakdown.annual_fee || 0)
                      ).toLocaleString()}</span>
                    </div>

                    {/* CONDITIONAL portion: annual perks. Only realized if user uses them. */}
                    {selected.ev_breakdown.annual_value_usd > 0 && (
                      <>
                        <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.1em', marginTop: 10, marginBottom: 4 }}>
                          Conditional (if you actually use the perks)
                        </div>
                        <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                          <span style={{ color: T.textSec }}>Annual benefits (credits, free nights, status)</span>
                          <span style={{ fontWeight: 700, color: T.purple }}>+${Math.round(selected.ev_breakdown.annual_value_usd).toLocaleString()}</span>
                        </div>
                      </>
                    )}

                    <div style={{ display: 'flex', justifyContent: 'space-between', borderTop: `1px solid ${T.borderSoft}`, marginTop: 8, paddingTop: 6 }}>
                      <span style={{ color: T.textSec, fontWeight: 700 }}>Net first-year EV (max)</span>
                      <span style={{ fontWeight: 800, color: T.accent }}>${Math.round(selected.net_ev).toLocaleString()}</span>
                    </div>
                  </div>
                  <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMain, marginTop: 8, fontStyle: 'italic', lineHeight: 1.4 }}>
                    {selected.ev_breakdown.annual_value_usd > 0
                      ? `Guaranteed portion lands regardless. Conditional portion ($${Math.round(selected.ev_breakdown.annual_value_usd).toLocaleString()}) only if you redeem the credits, free nights, or status benefits — unused perks are $0.`
                      : 'Conservative estimate: counts only earnings on the min-spend needed to hit the bonus. Category bonuses on everyday spending are upside beyond this.'}
                  </div>
                </div>
              )}

              {/* LLM reasoning — more prominent when the card was an LLM pick,
                  since that's the only place the LLM's output actually shows. */}
              {selected.rationale && selected.source === 'llm' && (
                <div style={{
                  marginTop: 16, padding: '12px 14px', borderRadius: 10,
                  background: `${T.purple}10`, border: `1px solid ${T.purple}30`,
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 6 }}>
                    <div style={{ fontSize: 11, color: T.purple, fontFamily: fontMono, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.1em' }}>
                      ● LLM Reasoning
                    </div>
                    <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono }}>
                      — why the planner picked this card for you
                    </div>
                  </div>
                  <div style={{ fontSize: 13, color: T.text, lineHeight: 1.55 }}>{selected.rationale}</div>
                </div>
              )}
              {/* Fallback rationale for cards that happen to carry one but aren't LLM picks */}
              {selected.rationale && selected.source !== 'llm' && (
                <div style={{ marginTop: 16 }}>
                  <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.1em', marginBottom: 6 }}>Why this card</div>
                  <div style={{ fontSize: 13, color: T.textSec, lineHeight: 1.55 }}>{selected.rationale}</div>
                </div>
              )}

              {selected.warnings?.length > 0 && (
                <div style={{ marginTop: 16, padding: '10px 12px', borderRadius: 8, background: `${T.gold}10`, border: `1px solid ${T.gold}30` }}>
                  <div style={{ fontSize: 11, color: T.gold, fontWeight: 700, fontFamily: fontMono, textTransform: 'uppercase' }}>⚠ Warning</div>
                  <div style={{ fontSize: 13, color: T.textSec, marginTop: 4 }}>{selected.warnings[0].message}</div>
                </div>
              )}

              {selected.trend && (
                <div style={{ marginTop: 18 }}>
                  <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.1em', marginBottom: 8 }}>Bonus History</div>
                  <TrendChart cardName={selected.card_name} theme={T} height={150} />
                </div>
              )}
            </Panel>
          </div>
        )}
      </div>

      {/* Multi-card horizon plan — click a card above to pin as "now". */}
      <div style={{ marginTop: 40 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 16, gap: 16, flexWrap: 'wrap' }}>
          <div style={{ flex: 1, minWidth: 240 }}>
            <h2 style={{ fontSize: 24, fontWeight: 800, margin: 0, letterSpacing: '-0.02em' }}>Optimal Multi-Card Plan</h2>
            <div style={{ fontSize: 13, color: T.textSec, marginTop: 4 }}>
              {forceFirstCardId
                ? <>Pinned: <b style={{ color: T.accent }}>{merged.find((c) => c.card_id === forceFirstCardId)?.card_name || forceFirstCardId}</b> as today's choice — plan below is what to open next.</>
                : <>{horizon}-month sequence · click a card above to pin it as today's choice.</>}
            </div>
          </div>

          {/* Horizon picker (6–12 months) */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono, letterSpacing: '0.08em', textTransform: 'uppercase' }}>
              Horizon: {horizon}mo
            </div>
            <input
              type="range" min="6" max="12" step="1" value={horizon}
              onChange={(e) => setHorizon(parseInt(e.target.value, 10))}
              style={{ width: 120 }}
            />
            {forceFirstCardId && (
              <div
                onClick={() => setForceFirstCardId(null)}
                title="Unpin and let the simulator pick the m+0 card"
                style={{
                  cursor: 'pointer', padding: '6px 12px', borderRadius: 7,
                  fontSize: 11, fontWeight: 700, fontFamily: fontMono,
                  background: T.shimmerSub, color: T.textSec,
                  border: `1px solid ${T.border}`,
                }}>
                ✕ Unpin
              </div>
            )}
          </div>
        </div>

        <Panel glow>
          {path.length > 0 ? (
            <>
              <div style={{ display: 'flex', gap: 0, alignItems: 'stretch', overflowX: 'auto', paddingBottom: 4 }}>
                {path.map((s, i) => (
                  <div key={i} style={{ flex: 1, minWidth: 200, position: 'relative', paddingRight: i < path.length - 1 ? 20 : 0 }}>
                    <div style={{ position: 'absolute', top: 22, left: 48, right: i < path.length - 1 ? 0 : 48, height: 2, background: `linear-gradient(90deg, ${T.accent}, ${T.accent}40)` }}/>
                    <div style={{ position: 'relative', zIndex: 1 }}>
                      <div style={{
                        width: 48, height: 48, borderRadius: '50%',
                        background: T.gradAccent,
                        display: 'flex', alignItems: 'center', justifyContent: 'center',
                        color: T.bg === '#f8f7f4' ? '#fff' : T.bg,
                        fontWeight: 900, fontFamily: fontMono, fontSize: 14,
                      }}>{i + 1}</div>
                      <div style={{ marginTop: 14, fontSize: 11, color: T.textTer, fontFamily: fontMono, letterSpacing: '0.12em', fontWeight: 700 }}>
                        {s.month === 0 ? 'NOW' : `MONTH +${s.month}`}
                      </div>
                      <div style={{ fontSize: 16, fontWeight: 700, marginTop: 4, maxWidth: 180, lineHeight: 1.25 }}>
                        {s.card_name}
                      </div>
                      <div style={{ fontSize: 15, fontWeight: 800, color: T.accent, fontFamily: fontMono, marginTop: 6 }}>
                        {i === 0 ? `$${Math.round(s.cumulative_ev).toLocaleString()}` : `+$${Math.round(s.cumulative_ev - path[i-1].cumulative_ev).toLocaleString()}`}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
              <div style={{ borderTop: `1px solid ${T.border}`, marginTop: 20, paddingTop: 16, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ fontSize: 13, color: T.textSec }}>Total first-year value if you follow this plan</div>
                <div style={{ fontSize: 28, fontWeight: 900, color: T.accent, fontFamily: fontMono }}>
                  ${Math.round(totalEv || 0).toLocaleString()}
                </div>
              </div>
              {/* Plan Agent reasoning — LLM-generated explanation grounded
                  in the user's full profile (goal, 5/24, held cards, business). */}
              {simData?.plan_reasoning && (
                <div style={{
                  marginTop: 16, padding: '14px 16px', borderRadius: 10,
                  background: `${T.purple}10`, border: `1px solid ${T.purple}30`,
                }}>
                  <div style={{ fontSize: 10, color: T.purple, fontFamily: fontMono, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.12em', marginBottom: 8 }}>
                    ● PLAN AGENT — why this sequence
                  </div>
                  <div style={{ fontSize: 13, color: T.text, lineHeight: 1.6, whiteSpace: 'pre-wrap' }}>
                    {simData.plan_reasoning}
                  </div>
                </div>
              )}
            </>
          ) : (
            <div style={{ padding: 20, textAlign: 'center', color: T.textTer, fontSize: 14 }}>
              {recLoading ? 'Computing optimal sequence…' : 'No multi-card plan available within this horizon.'}
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// MY CARDS — Grid of owned cards + category picker
// ──────────────────────────────────────────────────────────────────────
function MyCardsWeb({ setTab }) {
  const T = useTheme();
  const { user } = useUser();
  const held = user.held_cards || [];

  // Fetch full card details (with multipliers) for each held card from /api/cards/{id}
  const [heldDetails, setHeldDetails] = useState([]);
  useEffect(() => {
    let cancelled = false;
    Promise.all(
      held.map((h) =>
        fetch(`/api/cards/${encodeURIComponent(h.card_id)}`)
          .then((r) => r.ok ? r.json() : null)
          .catch(() => null)
      )
    ).then((results) => {
      if (!cancelled) setHeldDetails(results.filter(Boolean));
    });
    return () => { cancelled = true; };
  }, [JSON.stringify(held.map((h) => h.card_id))]);

  // Compute best held card per spend category
  const CATEGORY_ICONS = {
    rent: '🏠', grocery: '🛒', dining: '🍽️', gas: '⛽', travel: '✈️',
    streaming: '📺', online_shopping: '📦', transit: '🚇', other: '📦',
  };
  const categoryPicks = useMemo(() => {
    const picks = [];
    for (const [cat, amount] of Object.entries(user.monthly_spend || {})) {
      if (!amount) continue;
      let best = null;
      let bestMultEV = -1;
      let reason = '';
      for (const d of heldDetails) {
        const mult = (d.category_multipliers || {})[cat];
        const rate = mult != null ? mult : (d.base_rate || 1);
        const cpp = d.point_value_cpp || 1;
        const ev = rate * cpp;  // relative value per $
        if (ev > bestMultEV) {
          bestMultEV = ev;
          best = d;
          reason = mult != null
            ? `${rate}x in '${cat}' @ ${cpp.toFixed(1)}cpp — best match`
            : `Base rate ${rate}x @ ${cpp.toFixed(1)}cpp — no category bonus`;
        }
      }
      picks.push({
        cat: cat.charAt(0).toUpperCase() + cat.slice(1).replace(/_/g, ' '),
        amount,
        icon: CATEGORY_ICONS[cat] || '•',
        card: best?.name || 'No card in wallet',
        reason: heldDetails.length > 0 ? reason : 'Add cards to your profile to get personalized picks',
      });
    }
    picks.sort((a, b) => b.amount - a.amount);
    return picks;
  }, [heldDetails, JSON.stringify(user.monthly_spend)]);

  return (
    <div>
      <h1 style={{ fontSize: 38, fontWeight: 900, margin: 0, letterSpacing: '-0.03em' }}>My Cards</h1>
      <div style={{ fontSize: 15, color: T.textSec, marginTop: 6, marginBottom: 32 }}>
        What you hold, what to use, and what to consider canceling.
      </div>

      {/* Held cards grid */}
      <div style={{ fontSize: 12, fontWeight: 600, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.1em', marginBottom: 12 }}>
        Your Wallet · {held.length} card{held.length !== 1 ? 's' : ''}
      </div>

      {held.length === 0 ? (
        <Panel style={{ padding: 40, textAlign: 'center' }}>
          <div style={{ fontSize: 16, color: T.textTer, marginBottom: 12 }}>You haven't added any cards yet.</div>
          <div onClick={() => setTab('profile')} style={{
            display: 'inline-block', padding: '10px 18px', borderRadius: 10,
            background: T.gradAccent, color: T.bg === '#f8f7f4' ? '#fff' : T.bg,
            fontWeight: 700, fontSize: 13, cursor: 'pointer',
          }}>Add cards in Profile →</div>
        </Panel>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 14, marginBottom: 32 }}>
          {held.map((c, i) => (
            <div key={c.card_id} style={{
              padding: 18, borderRadius: 14,
              background: `linear-gradient(135deg, ${issuerColor(c.issuer)}, ${issuerColor(c.issuer)}cc)`,
              color: '#fff', minHeight: 150, display: 'flex', flexDirection: 'column', justifyContent: 'space-between',
            }}>
              <div>
                <div style={{ fontSize: 11, opacity: 0.7, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.1em' }}>
                  {c.issuer}
                </div>
                <div style={{ fontSize: 18, fontWeight: 700, marginTop: 6, lineHeight: 1.25 }}>
                  {c.card_name}
                </div>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end' }}>
                <div>
                  <div style={{ fontSize: 10, opacity: 0.6, fontFamily: fontMono }}>OPENED</div>
                  <div style={{ fontSize: 13, fontFamily: fontMono, fontWeight: 600 }}>{c.opened_date}</div>
                </div>
                <div style={{ fontSize: 13, fontWeight: 600, fontFamily: fontMono }}>
                  {c.annual_fee ? `$${c.annual_fee}/yr` : '$0 AF'}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Category picker */}
      <h2 style={{ fontSize: 22, fontWeight: 800, letterSpacing: '-0.02em', margin: '32px 0 12px' }}>
        Which card to use for each purchase
      </h2>
      <div style={{ fontSize: 13, color: T.textSec, marginBottom: 16 }}>
        Based on your spending and current bonus chases.
      </div>

      <Panel padding={0}>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 140px 1.5fr 2fr', gap: 0, padding: '14px 22px', borderBottom: `1px solid ${T.border}`, fontSize: 11, fontWeight: 700, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.1em' }}>
          <div>Category</div>
          <div style={{ textAlign: 'right' }}>Monthly</div>
          <div>Use This Card</div>
          <div>Why</div>
        </div>
        {categoryPicks.map((c, i) => (
          <div key={i} style={{ display: 'grid', gridTemplateColumns: '1fr 140px 1.5fr 2fr', gap: 0, padding: '16px 22px', borderBottom: i < categoryPicks.length - 1 ? `1px solid ${T.borderSoft}` : 'none', alignItems: 'center' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span style={{ fontSize: 20 }}>{c.icon}</span>
              <span style={{ fontSize: 14, fontWeight: 600 }}>{c.cat}</span>
            </div>
            <div style={{ textAlign: 'right', fontSize: 13, color: T.textSec, fontFamily: fontMono }}>${c.amount}</div>
            <div style={{ fontSize: 13, fontWeight: 700, color: T.accent }}>{c.card}</div>
            <div style={{ fontSize: 12, color: T.textSec }}>{c.reason}</div>
          </div>
        ))}
      </Panel>
    </div>
  );
}

const issuerColorMap = {
  'Chase': '#1e3a5f', 'Amex': '#3d3d4a', 'Citi': '#002d72', 'Capital One': '#d03027',
  'Bank of America': '#012169', 'Barclays': '#00aeef', 'US Bank': '#1a4980',
  'Discover': '#ff6000', 'Wells Fargo': '#b31b1b', 'Bilt': '#2a2a3e',
};
function issuerColor(issuer) {
  return issuerColorMap[issuer] || '#2a2a3e';
}

// ──────────────────────────────────────────────────────────────────────
// REMINDERS — Timeline with filter chips
// ──────────────────────────────────────────────────────────────────────
function RemindersWeb() {
  const T = useTheme();
  const { rec } = useData();
  const { fullResponse, loading } = rec;
  const [filter, setFilter] = useState('all');

  const wallet = fullResponse?.wallet_snapshot;
  const backendReminders = fullResponse?.reminders || [];

  // Synthesize from wallet
  const synthesized = [];
  if (wallet?.active_bonus_chases) {
    for (const b of wallet.active_bonus_chases) {
      synthesized.push({
        type: 'bonus_deadline',
        title: `${b.card || 'Bonus'} — Min Spend`,
        desc: `$${(b.spend_remaining || 0).toLocaleString()} remaining to earn signup bonus`,
        action: 'Route spend here; avoid charging elsewhere',
        days_left: b.days_left,
        urgency: (b.days_left != null && b.days_left <= 30) ? 'urgent' : 'soon',
      });
    }
  }
  if (wallet?.upcoming_annual_fees) {
    for (const f of wallet.upcoming_annual_fees) {
      synthesized.push({
        type: 'fee_posting',
        title: `${f.card} — Annual Fee Due`,
        desc: `$${f.fee?.toFixed(0)} fee posts on ${f.due_date}`,
        action: 'Call retention, downgrade, or cancel',
        days_left: f.days_until,
        urgency: (f.days_until != null && f.days_until <= 30) ? 'urgent' : 'upcoming',
      });
    }
  }
  const reminders = [...backendReminders.map((r) => ({ ...r, type: r.type || r.reminder_type, title: `${r.card_name} — ${(r.type || '').replace(/_/g, ' ')}` })), ...synthesized];

  const filtered = filter === 'all' ? reminders : reminders.filter((r) => r.urgency === filter || r.type === filter);

  const urgencyColor = {
    urgent: T.red, soon: T.gold, upcoming: T.orange, future: T.purple, info: T.blue,
  };

  return (
    <div>
      <h1 style={{ fontSize: 38, fontWeight: 900, margin: 0, letterSpacing: '-0.03em' }}>Reminders</h1>
      <div style={{ fontSize: 15, color: T.textSec, marginTop: 6, marginBottom: 24 }}>
        Deadlines, fees, cancellations, and offers — all in one place.
      </div>

      {/* Filter chips */}
      <div style={{ display: 'flex', gap: 8, marginBottom: 20, flexWrap: 'wrap' }}>
        {[
          ['all', 'All', reminders.length],
          ['urgent', 'Urgent', reminders.filter((r) => r.urgency === 'urgent').length],
          ['soon', 'Soon', reminders.filter((r) => r.urgency === 'soon').length],
          ['bonus_deadline', 'Bonus deadlines', reminders.filter((r) => r.type === 'bonus_deadline').length],
          ['fee_posting', 'Fees', reminders.filter((r) => r.type === 'fee_posting').length],
        ].map(([id, label, count]) => (
          <div key={id}
            onClick={() => setFilter(id)}
            style={{
              cursor: 'pointer', padding: '8px 16px', borderRadius: 20,
              background: filter === id ? T.accent : T.panel,
              color: filter === id ? (T.bg === '#f8f7f4' ? '#fff' : T.bg) : T.textSec,
              border: `1px solid ${filter === id ? T.accent : T.border}`,
              fontSize: 13, fontWeight: 600,
              transition: 'all 0.15s',
            }}>
            {label} {count > 0 && <span style={{ opacity: 0.7 }}>· {count}</span>}
          </div>
        ))}
      </div>

      {/* Timeline */}
      {filtered.length === 0 ? (
        <Panel style={{ padding: 40, textAlign: 'center' }}>
          <div style={{ fontSize: 15, color: T.textTer }}>
            {loading ? 'Loading reminders…' : 'No reminders match this filter.'}
          </div>
        </Panel>
      ) : (
        <div>
          {filtered.map((r, i) => {
            const color = urgencyColor[r.urgency] || T.textTer;
            return (
              <div key={i} style={{ display: 'flex', gap: 16, marginBottom: 12 }}>
                <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', width: 16 }}>
                  <div style={{ width: 12, height: 12, borderRadius: '50%', background: color, flexShrink: 0 }}/>
                  {i < filtered.length - 1 && <div style={{ width: 2, flex: 1, background: T.borderSoft, marginTop: 4 }}/>}
                </div>
                <Panel style={{ flex: 1, padding: 18 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 6 }}>
                    <div style={{ fontSize: 16, fontWeight: 700 }}>{r.title}</div>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                      <div style={{ fontSize: 11, fontWeight: 700, color, padding: '3px 10px', background: `${color}15`, borderRadius: 6, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                        {r.urgency || 'info'}
                      </div>
                      {r.days_left != null && (
                        <div style={{ fontSize: 12, fontWeight: 600, color, fontFamily: fontMono }}>
                          {r.days_left}d left
                        </div>
                      )}
                    </div>
                  </div>
                  <div style={{ fontSize: 13, color: T.textSec, lineHeight: 1.5, marginBottom: 8 }}>{r.desc || r.details}</div>
                  {r.action && (
                    <div style={{ fontSize: 12, color: T.textTer, padding: '8px 12px', background: T.shimmerSub, borderRadius: 8 }}>
                      <strong style={{ color: T.textSec }}>Action:</strong> {r.action}
                    </div>
                  )}
                </Panel>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// PROFILE — Reuse the mobile ProfileForm but center it nicely
// ──────────────────────────────────────────────────────────────────────
function ProfileWeb({ onSubmit }) {
  const T = useTheme();
  const { user, query, setUser, setQuery } = useUser();

  const handleSubmit = (newProfile, newQuery) => {
    // Force-invalidate the rec/rank/sim caches so the Plan Agent re-runs
    // against the updated profile regardless of whether the stringified
    // user happens to equal a cached key (e.g. small reordering, number
    // coercions). The user clicked "Get Personalized Recommendations"
    // expecting a fresh answer — honor that literally.
    clearRecommendationCache();
    setUser(newProfile);
    setQuery(newQuery);
    if (onSubmit) onSubmit(newProfile, newQuery);
  };

  return (
    <div>
      <h1 style={{ fontSize: 38, fontWeight: 900, margin: 0, letterSpacing: '-0.03em' }}>Your Profile</h1>
      <div style={{ fontSize: 15, color: T.textSec, marginTop: 6, marginBottom: 32 }}>
        Tell us about you to personalize every recommendation. Saved to this device only.
      </div>

      <div style={{ maxWidth: 640 }}>
        <Panel style={{ padding: 32 }}>
          <ProfileForm theme={T} onSubmit={handleSubmit} />
        </Panel>
      </div>
    </div>
  );
}
