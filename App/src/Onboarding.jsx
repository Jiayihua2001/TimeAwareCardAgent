/**
 * Onboarding.jsx — First-run wizard that collects profile essentials
 *
 * Multi-step flow:
 *   1. Welcome
 *   2. Goal (travel / cashback / both)
 *   3. Life stage (student / working / established)
 *   4. Credit score — optional, with "Don't know yet"
 *   5. Annual income — optional
 *   6. Monthly spending — category sliders
 *   7. Held cards — optional quick add
 *   8. Done — recap
 *
 * Works for both mobile (phone-frame) and desktop (full-page).
 * Detects viewport and uses the same layout for both.
 */

import { useState, useEffect } from 'react';
import { useUser } from './UserContext.jsx';
import { DEFAULT_USER, clearRecommendationCache } from './useRecommendations.js';
import { getCards } from './api.js';

const fontMain = "'Satoshi', 'SF Pro Display', -apple-system, sans-serif";
const fontMono = "'JetBrains Mono', ui-monospace, monospace";

const palette = {
  bg: '#0b0b12',
  bgLight: '#f8f7f4',
  panel: 'rgba(255,255,255,0.04)',
  panelLight: '#ffffff',
  border: 'rgba(255,255,255,0.08)',
  borderLight: 'rgba(0,0,0,0.08)',
  text: '#f5f5fa',
  textLight: '#0f1014',
  textSec: '#b0b0c4',
  textSecLight: '#4a4a62',
  textTer: '#7a7a96',
  textTerLight: '#8888a0',
  accent: '#6ee7b7',
  accentLight: '#0f766e',
  accentDim: 'rgba(110,231,183,0.14)',
  accentDimLight: 'rgba(15,118,110,0.08)',
  gradAccent: 'linear-gradient(135deg,#6ee7b7,#34d399)',
  gradAccentLight: 'linear-gradient(135deg,#0f766e,#0d9488)',
};

const STORAGE_DONE_KEY = 'card-agent-onboarded';
const STORAGE_DRAFT_KEY = 'card-agent-onboarding-draft';

const STEPS = [
  'welcome',
  'goal',
  'stage',
  'score',
  'income',
  'spend',
  'business',
  'preferences',
  'cards',
  'done',
];

// ── Root component ───────────────────────────────────────────────────

export default function Onboarding({ onComplete, onSkip, isDark = false }) {
  const T = useMemoTheme(isDark);
  const { user, setUser } = useUser();

  // Draft state (loaded from localStorage if user partially completed)
  const [draft, setDraft] = useState(() => {
    try {
      const raw = localStorage.getItem(STORAGE_DRAFT_KEY);
      if (raw) return { ...DEFAULT_USER, ...JSON.parse(raw) };
    } catch (_) {}
    // Start from user's current profile if one exists (for re-run scenarios)
    return { ...DEFAULT_USER, ...user, monthly_spend: { ...(user?.monthly_spend || {}) }, held_cards: [...(user?.held_cards || [])] };
  });
  const [stepIdx, setStepIdx] = useState(0);

  const step = STEPS[stepIdx];
  const isLast = stepIdx === STEPS.length - 1;

  // Persist draft
  useEffect(() => {
    try { localStorage.setItem(STORAGE_DRAFT_KEY, JSON.stringify(draft)); } catch (_) {}
  }, [draft]);

  const updateDraft = (patch) => setDraft((d) => ({ ...d, ...patch }));
  const updateSpend = (cat, amount) => setDraft((d) => ({
    ...d,
    monthly_spend: { ...d.monthly_spend, [cat]: amount },
  }));

  const next = () => setStepIdx((i) => Math.min(STEPS.length - 1, i + 1));
  const back = () => setStepIdx((i) => Math.max(0, i - 1));

  const finish = () => {
    clearRecommendationCache();  // new profile → force re-fetch with fresh data
    setUser(draft);
    try {
      localStorage.setItem(STORAGE_DONE_KEY, 'true');
      localStorage.removeItem(STORAGE_DRAFT_KEY);
    } catch (_) {}
    if (onComplete) onComplete(draft);
  };

  const skipAll = () => {
    clearRecommendationCache();
    setUser(draft);
    try { localStorage.setItem(STORAGE_DONE_KEY, 'true'); } catch (_) {}
    if (onSkip) onSkip();
  };

  return (
    <div style={{
      position: 'fixed', inset: 0, zIndex: 10000,
      background: T.bg,
      display: 'flex', flexDirection: 'column',
      fontFamily: fontMain, color: T.text,
      animation: 'fadeIn 0.4s ease-out',
    }}>
      <style>{`
        @keyframes fadeIn { from { opacity: 0; } to { opacity: 1; } }
        @keyframes slideIn { from { opacity: 0; transform: translateY(12px); } to { opacity: 1; transform: translateY(0); } }
        @keyframes pop { from { transform: scale(0.96); opacity: 0; } to { transform: scale(1); opacity: 1; } }
      `}</style>

      {/* Top bar with progress + skip */}
      <div style={{
        padding: '20px 28px', display: 'flex', alignItems: 'center', gap: 20,
        borderBottom: `1px solid ${T.border}`,
      }}>
        {/* Logo */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div style={{
            width: 32, height: 32, borderRadius: 8,
            background: T.gradAccent,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            color: isDark ? T.bg : '#fff', fontWeight: 900, fontSize: 16, fontFamily: fontMono,
          }}>C</div>
          <div style={{ fontWeight: 700, fontSize: 15 }}>card-agent</div>
        </div>

        {/* Progress */}
        <div style={{ flex: 1, display: 'flex', gap: 6 }}>
          {STEPS.map((s, i) => (
            <div key={s} style={{
              flex: 1, height: 3, borderRadius: 2,
              background: i <= stepIdx ? T.accent : T.border,
              transition: 'background 0.3s',
            }}/>
          ))}
        </div>

        {/* Skip */}
        {!isLast && (
          <div onClick={skipAll} style={{ cursor: 'pointer', fontSize: 12, color: T.textTer, fontFamily: fontMono, letterSpacing: '0.06em' }}>
            Skip for now
          </div>
        )}
      </div>

      {/* Step content */}
      <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', alignItems: 'center', padding: '40px 24px 120px' }}>
        <div style={{ width: '100%', maxWidth: 560, animation: 'slideIn 0.4s ease-out' }} key={step}>
          {step === 'welcome' && <WelcomeStep T={T} onNext={next} />}
          {step === 'goal' && <GoalStep T={T} value={draft.goal} onChange={(v) => updateDraft({ goal: v })} />}
          {step === 'stage' && <StageStep T={T} value={draft.user_type} onChange={(v) => updateDraft({ user_type: v })} />}
          {step === 'score' && <ScoreStep T={T} draft={draft} update={updateDraft} />}
          {step === 'income' && <IncomeStep T={T} draft={draft} update={updateDraft} />}
          {step === 'spend' && <SpendStep T={T} spend={draft.monthly_spend} updateSpend={updateSpend} />}
          {step === 'business' && <BusinessStep T={T} value={!!draft.has_business} onChange={(v) => updateDraft({ has_business: v })} />}
          {step === 'preferences' && <PreferencesStep T={T} draft={draft} update={updateDraft} />}
          {step === 'cards' && <CardsStep T={T} held={draft.held_cards || []} onChange={(h) => updateDraft({ held_cards: h })} />}
          {step === 'done' && <DoneStep T={T} draft={draft} />}
        </div>
      </div>

      {/* Bottom bar with navigation */}
      <div style={{
        position: 'sticky', bottom: 0, padding: '20px 28px',
        background: T.navBg || T.bg,
        borderTop: `1px solid ${T.border}`,
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        backdropFilter: 'blur(12px)', WebkitBackdropFilter: 'blur(12px)',
      }}>
        {stepIdx > 0 && step !== 'welcome' ? (
          <div onClick={back} style={{ cursor: 'pointer', padding: '10px 18px', fontSize: 14, fontWeight: 600, color: T.textSec }}>
            ← Back
          </div>
        ) : <div/>}

        <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono, letterSpacing: '0.08em' }}>
          STEP {stepIdx + 1} / {STEPS.length}
        </div>

        {step === 'welcome' ? (
          <PrimaryButton T={T} onClick={next}>Get Started →</PrimaryButton>
        ) : isLast ? (
          <PrimaryButton T={T} onClick={finish}>See my recommendations →</PrimaryButton>
        ) : (
          <PrimaryButton T={T} onClick={next}>Continue →</PrimaryButton>
        )}
      </div>
    </div>
  );
}

// ── Steps ────────────────────────────────────────────────────────────

function WelcomeStep({ T, onNext }) {
  return (
    <div style={{ textAlign: 'center', padding: '40px 0' }}>
      <div style={{ fontSize: 64, marginBottom: 16 }}>💳</div>
      <h1 style={{ fontSize: 44, fontWeight: 900, margin: 0, letterSpacing: '-0.04em', lineHeight: 1.05 }}>
        Find your best<br/>next credit card.
      </h1>
      <p style={{ fontSize: 16, color: T.textSec, lineHeight: 1.55, marginTop: 20, maxWidth: 420, marginLeft: 'auto', marginRight: 'auto' }}>
        We'll ask a few things about you, then search live offers from the web and score them against your profile.
        Takes about a minute.
      </p>
      <div style={{ marginTop: 32, display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 12, maxWidth: 480, marginLeft: 'auto', marginRight: 'auto' }}>
        {[
          ['Live', 'Real offers, updated daily'],
          ['Honest', 'Transparent EV breakdown'],
          ['Smart', 'Respects 5/24 & lifetime rules'],
        ].map(([h, s], i) => (
          <div key={i} style={{
            padding: 16, borderRadius: 12,
            border: `1px solid ${T.border}`,
            background: T.panel,
          }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: T.accent, fontFamily: fontMono, letterSpacing: '0.1em', textTransform: 'uppercase' }}>{h}</div>
            <div style={{ fontSize: 13, color: T.textSec, marginTop: 6, lineHeight: 1.4 }}>{s}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

function GoalStep({ T, value, onChange }) {
  const options = [
    { id: 'travel', emoji: '✈️', title: 'Travel', desc: 'Points & miles for flights and hotels' },
    { id: 'cashback', emoji: '💰', title: 'Cashback', desc: 'Simple cash back on what you spend' },
    { id: 'both', emoji: '⚖️', title: 'Both', desc: 'Flexible mix — value across the board' },
  ];
  return (
    <StepShell T={T} title="What's your goal?" subtitle="This shapes every recommendation we'll make.">
      <div style={{ display: 'grid', gap: 12 }}>
        {options.map((opt) => (
          <BigOption key={opt.id} T={T} selected={value === opt.id} onClick={() => onChange(opt.id)}
            emoji={opt.emoji} title={opt.title} desc={opt.desc} />
        ))}
      </div>
    </StepShell>
  );
}

function BusinessStep({ T, value, onChange }) {
  const options = [
    { id: true,  emoji: '💼', title: 'Yes — I have a business', desc: 'Sole proprietorship, side gig, freelance, LLC, or anything with revenue. Business cards will be considered.' },
    { id: false, emoji: '🙅', title: 'No — personal use only', desc: 'We\'ll demote business cards so they don\'t crowd out your personal options. You can change this later.' },
  ];
  return (
    <StepShell T={T} title="Do you have a business?" subtitle="Even a small side gig, freelance income, or LLC qualifies. Amex and Chase accept SSN-as-EIN for sole props.">
      <div style={{ display: 'grid', gap: 12 }}>
        {options.map((opt) => (
          <BigOption key={String(opt.id)} T={T} selected={value === opt.id} onClick={() => onChange(opt.id)}
            emoji={opt.emoji} title={opt.title} desc={opt.desc} />
        ))}
      </div>
    </StepShell>
  );
}

function PreferencesStep({ T, draft, update }) {
  const feeOptions = [
    { val: 0,    label: '$0 only', desc: 'No annual fee under any circumstances' },
    { val: 100,  label: '≤ $100',  desc: 'Low-fee cards like CSP, Chase Marriott Boundless' },
    { val: 300,  label: '≤ $300',  desc: 'Mid-tier — up to Amex Gold / Venture X territory' },
    { val: 700,  label: '≤ $700',  desc: 'Premium — up to Amex Platinum / CSR' },
    { val: null, label: 'No cap',  desc: 'Any card, if the value justifies it' },
  ];
  const freqOptions = [
    { id: 'rarely',     emoji: '🏠', title: 'Rarely',    desc: '0–2 trips a year. Premium travel credits probably go unused.' },
    { id: 'occasional', emoji: '✈️', title: 'Occasional', desc: '3–8 trips a year. Some premium credits make sense.' },
    { id: 'frequent',   emoji: '🌍', title: 'Frequent',   desc: '9+ trips a year. Lounge access and annual credits are gold.' },
  ];
  return (
    <StepShell T={T} title="A couple of preferences" subtitle="These sharpen our ranking. Both are optional — skip and we'll use sensible defaults.">
      <div style={{ marginBottom: 24 }}>
        <div style={{ fontSize: 13, fontWeight: 700, color: T.textSec, marginBottom: 10, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.08em' }}>
          Max annual fee you'd consider
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 8 }}>
          {feeOptions.map((o) => {
            const selected = draft.max_annual_fee_pref === o.val;
            return (
              <div key={String(o.val)} onClick={() => update({ max_annual_fee_pref: o.val })}
                title={o.desc}
                style={{
                  cursor: 'pointer', padding: '10px 12px', borderRadius: 10,
                  border: `1px solid ${selected ? T.accent : T.border}`,
                  background: selected ? T.accentDim : T.panel,
                  fontSize: 13, fontWeight: 600,
                  color: selected ? T.accent : T.text,
                  textAlign: 'center',
                }}>
                {o.label}
              </div>
            );
          })}
        </div>
      </div>
      <div>
        <div style={{ fontSize: 13, fontWeight: 700, color: T.textSec, marginBottom: 10, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.08em' }}>
          How often do you travel?
        </div>
        <div style={{ display: 'grid', gap: 10 }}>
          {freqOptions.map((o) => (
            <BigOption key={o.id} T={T} selected={draft.travel_frequency === o.id}
              onClick={() => update({ travel_frequency: o.id })}
              emoji={o.emoji} title={o.title} desc={o.desc} />
          ))}
        </div>
      </div>
    </StepShell>
  );
}

function StageStep({ T, value, onChange }) {
  const options = [
    { id: 'student', emoji: '🎓', title: 'Student', desc: 'Just getting started with credit' },
    { id: 'working', emoji: '💼', title: 'Working professional', desc: 'Established job, building credit' },
    { id: 'established', emoji: '📈', title: 'Experienced', desc: 'Strong credit, comfortable with strategy' },
  ];
  return (
    <StepShell T={T} title="Where are you in your credit journey?">
      <div style={{ display: 'grid', gap: 12 }}>
        {options.map((opt) => (
          <BigOption key={opt.id} T={T} selected={value === opt.id} onClick={() => onChange(opt.id)}
            emoji={opt.emoji} title={opt.title} desc={opt.desc} />
        ))}
      </div>
    </StepShell>
  );
}

function ScoreStep({ T, draft, update }) {
  const unknown = draft.credit_score_known === false;
  return (
    <StepShell T={T}
      title="What's your credit score?"
      subtitle="We use this to filter out cards you likely won't get approved for. Totally optional — we'll estimate if you skip.">
      <div style={{ background: T.panel, border: `1px solid ${T.border}`, borderRadius: 14, padding: 24 }}>
        <input
          type="number" min="300" max="850"
          value={draft.credit_score || ''}
          disabled={unknown}
          onChange={(e) => update({ credit_score: Number(e.target.value) || 0, credit_score_known: true })}
          placeholder="e.g. 740"
          style={{
            width: '100%', padding: '14px 16px',
            fontSize: 28, fontWeight: 700, fontFamily: fontMono,
            border: `2px solid ${unknown ? T.border : T.accent}`,
            borderRadius: 10, boxSizing: 'border-box',
            background: T.panelSubtle || T.panel,
            color: T.text, textAlign: 'center',
            opacity: unknown ? 0.4 : 1,
          }}
        />
        <div style={{ marginTop: 12, fontSize: 11, color: T.textTer, fontFamily: fontMono, textAlign: 'center', letterSpacing: '0.1em' }}>
          POOR 300 — 580 · FAIR — 670 · GOOD — 740 · EXCELLENT 850
        </div>
      </div>

      <label style={{ marginTop: 16, display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer', padding: 14, background: T.panel, border: `1px solid ${unknown ? T.accent : T.border}`, borderRadius: 10 }}>
        <input
          type="checkbox"
          checked={unknown}
          onChange={(e) => update({ credit_score_known: !e.target.checked })}
          style={{ width: 18, height: 18, accentColor: T.accent, cursor: 'pointer' }}
        />
        <div style={{ flex: 1 }}>
          <div style={{ fontSize: 14, fontWeight: 600 }}>I don't know yet</div>
          <div style={{ fontSize: 12, color: T.textSec, marginTop: 2 }}>
            Check free at Credit Karma, Experian, or your bank's app. We'll estimate for now.
          </div>
        </div>
      </label>
    </StepShell>
  );
}

function IncomeStep({ T, draft, update }) {
  return (
    <StepShell T={T}
      title="What's your annual income?"
      subtitle="Issuers ask for this on applications. Premium cards usually want $30K+. Optional — we won't share it.">
      <div style={{ background: T.panel, border: `1px solid ${T.border}`, borderRadius: 14, padding: 24 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <span style={{ fontSize: 28, color: T.textTer, fontWeight: 600, fontFamily: fontMono }}>$</span>
          <input
            type="number" min="0" step="1000"
            value={draft.annual_income || ''}
            onChange={(e) => update({ annual_income: Number(e.target.value) || 0 })}
            placeholder="e.g. 75000"
            style={{
              flex: 1, padding: '14px 16px',
              fontSize: 28, fontWeight: 700, fontFamily: fontMono,
              border: `2px solid ${T.accent}`,
              borderRadius: 10, boxSizing: 'border-box',
              background: T.panelSubtle || T.panel, color: T.text,
            }}
          />
        </div>
        <div style={{ marginTop: 14, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {[30000, 50000, 75000, 100000, 150000, 200000].map((v) => (
            <div key={v} onClick={() => update({ annual_income: v })}
              style={{
                padding: '6px 12px', borderRadius: 20, cursor: 'pointer',
                border: `1px solid ${draft.annual_income === v ? T.accent : T.border}`,
                background: draft.annual_income === v ? T.accentDim : 'transparent',
                color: draft.annual_income === v ? T.accent : T.textSec,
                fontSize: 12, fontFamily: fontMono, fontWeight: 600,
              }}>
              ${(v / 1000).toFixed(0)}K
            </div>
          ))}
        </div>
      </div>
      <div style={{ fontSize: 12, color: T.textTer, marginTop: 12, textAlign: 'center', lineHeight: 1.5 }}>
        Include salary + bonuses + side income. Household income if you're applying jointly.
      </div>
    </StepShell>
  );
}

function SpendStep({ T, spend, updateSpend }) {
  const categories = [
    { id: 'rent', label: 'Rent / Housing', emoji: '🏠', max: 5000, suggest: [800, 1500, 2500] },
    { id: 'grocery', label: 'Groceries', emoji: '🛒', max: 1500, suggest: [150, 300, 500] },
    { id: 'dining', label: 'Dining out', emoji: '🍽️', max: 1500, suggest: [100, 300, 600] },
    { id: 'travel', label: 'Travel', emoji: '✈️', max: 2000, suggest: [50, 200, 500] },
    { id: 'gas', label: 'Gas / Transport', emoji: '⛽', max: 800, suggest: [50, 150, 300] },
    { id: 'streaming', label: 'Streaming', emoji: '📺', max: 200, suggest: [20, 40, 80] },
    { id: 'online_shopping', label: 'Online shopping', emoji: '📦', max: 1500, suggest: [100, 300, 600] },
    { id: 'other', label: 'Other', emoji: '•', max: 2000, suggest: [100, 300, 500] },
  ];

  const total = Object.values(spend).reduce((a, b) => a + (b || 0), 0);

  return (
    <StepShell T={T}
      title="Your monthly spending"
      subtitle="Rough numbers are fine. This is how we estimate year-1 earnings from card rewards.">
      <div style={{ background: T.panel, border: `1px solid ${T.border}`, borderRadius: 14, padding: 20 }}>
        {categories.map((c, i) => (
          <div key={c.id} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '12px 0', borderBottom: i < categories.length - 1 ? `1px solid ${T.border}` : 'none' }}>
            <div style={{ fontSize: 20, width: 28 }}>{c.emoji}</div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ fontSize: 14, fontWeight: 600 }}>{c.label}</div>
              <div style={{ display: 'flex', gap: 4, marginTop: 6 }}>
                {c.suggest.map((v) => (
                  <div key={v} onClick={() => updateSpend(c.id, v)}
                    style={{
                      cursor: 'pointer', padding: '2px 8px', fontSize: 10, borderRadius: 4,
                      fontFamily: fontMono, fontWeight: 600,
                      background: spend[c.id] === v ? T.accentDim : 'transparent',
                      color: spend[c.id] === v ? T.accent : T.textTer,
                      border: `1px solid ${spend[c.id] === v ? T.accent : T.border}`,
                    }}>
                    ${v}
                  </div>
                ))}
              </div>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
              <span style={{ fontSize: 14, color: T.textTer, fontFamily: fontMono }}>$</span>
              <input
                type="number" min="0" step="10"
                value={spend[c.id] || 0}
                onChange={(e) => updateSpend(c.id, Number(e.target.value) || 0)}
                style={{
                  width: 80, padding: '6px 8px',
                  fontSize: 14, fontWeight: 600, fontFamily: fontMono,
                  border: `1px solid ${T.border}`, borderRadius: 6,
                  background: T.panelSubtle || T.panel, color: T.text,
                  textAlign: 'right',
                }}
              />
            </div>
          </div>
        ))}
      </div>
      <div style={{ marginTop: 16, padding: 14, background: T.accentDim, borderRadius: 10, textAlign: 'center' }}>
        <div style={{ fontSize: 11, color: T.accent, fontFamily: fontMono, letterSpacing: '0.1em', fontWeight: 700 }}>TOTAL MONTHLY SPEND</div>
        <div style={{ fontSize: 28, fontWeight: 900, color: T.accent, fontFamily: fontMono, marginTop: 4 }}>
          ${total.toLocaleString()}
        </div>
        <div style={{ fontSize: 12, color: T.textSec, marginTop: 2 }}>
          ${(total * 12).toLocaleString()} per year
        </div>
      </div>
    </StepShell>
  );
}

function CardsStep({ T, held, onChange }) {
  const [catalog, setCatalog] = useState(null);
  const [filter, setFilter] = useState('');
  const [pickerOpen, setPickerOpen] = useState(false);

  useEffect(() => {
    getCards().then(setCatalog).catch(() => setCatalog([]));
  }, []);

  const filtered = catalog
    ? catalog.filter((c) =>
        !filter ||
        c.name.toLowerCase().includes(filter.toLowerCase()) ||
        c.issuer.toLowerCase().includes(filter.toLowerCase())
      ).slice(0, 15)
    : [];

  const addCard = (card) => {
    if (held.find((c) => c.card_id === card.card_id)) return;
    const today = new Date().toISOString().slice(0, 10);
    onChange([
      ...held,
      {
        card_id: card.card_id,
        card_name: card.name,
        issuer: card.issuer,
        opened_date: today,
        annual_fee: card.annual_fee || 0,
        bonus_earned: true,
        is_active: true,
      },
    ]);
    setFilter('');
    setPickerOpen(false);
  };
  const removeCard = (id) => onChange(held.filter((c) => c.card_id !== id));

  return (
    <StepShell T={T}
      title="Any credit cards already?"
      subtitle="Helps us respect the Chase 5/24 rule, Amex lifetime limits, and avoid duplicate bonuses. Skip if you don't have any.">
      {held.length > 0 && (
        <div style={{ background: T.panel, border: `1px solid ${T.border}`, borderRadius: 12, padding: 12, marginBottom: 12 }}>
          {held.map((c) => (
            <div key={c.card_id} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '8px 4px', borderBottom: `1px solid ${T.border}` }}>
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: 14, fontWeight: 600 }}>{c.card_name}</div>
                <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono, marginTop: 2 }}>
                  {c.issuer} · opened {c.opened_date}
                </div>
              </div>
              <input
                type="date" value={c.opened_date}
                onChange={(e) => onChange(held.map((h) => h.card_id === c.card_id ? { ...h, opened_date: e.target.value } : h))}
                style={{ padding: '4px 8px', fontSize: 12, border: `1px solid ${T.border}`, borderRadius: 6, background: T.panelSubtle || T.panel, color: T.text, fontFamily: fontMono }}
              />
              <div onClick={() => removeCard(c.card_id)} style={{ cursor: 'pointer', fontSize: 20, color: T.red || '#dc2626', padding: '0 6px', fontWeight: 700 }}>×</div>
            </div>
          ))}
        </div>
      )}

      {!pickerOpen ? (
        <div onClick={() => setPickerOpen(true)} style={{
          padding: 16, borderRadius: 12, textAlign: 'center', cursor: 'pointer',
          border: `2px dashed ${T.accent}`, color: T.accent,
          fontSize: 14, fontWeight: 600,
          background: 'transparent',
        }}>
          + Add a card
        </div>
      ) : (
        <div style={{ padding: 12, border: `1px solid ${T.accent}`, borderRadius: 12, background: T.panel }}>
          <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
            <input
              autoFocus type="text" placeholder="Search by name or issuer…"
              value={filter} onChange={(e) => setFilter(e.target.value)}
              style={{
                flex: 1, padding: '8px 10px', fontSize: 13,
                border: `1px solid ${T.border}`, borderRadius: 6,
                background: T.panelSubtle || T.panel, color: T.text,
              }}
            />
            <div onClick={() => { setPickerOpen(false); setFilter(''); }} style={{ cursor: 'pointer', padding: '8px 12px', fontSize: 13, color: T.textSec }}>Cancel</div>
          </div>
          {catalog === null && <div style={{ padding: 10, color: T.textTer, fontSize: 12, textAlign: 'center' }}>Loading…</div>}
          {catalog && filtered.length === 0 && filter && (
            <div style={{ padding: 12, color: T.textTer, fontSize: 12, textAlign: 'center' }}>No match</div>
          )}
          <div style={{ maxHeight: 240, overflowY: 'auto' }}>
            {filtered.map((c) => (
              <div key={c.card_id} onClick={() => addCard(c)}
                style={{
                  padding: '8px 10px', cursor: 'pointer',
                  borderBottom: `1px solid ${T.border}`,
                  display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                }}>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontSize: 13, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.name}</div>
                  <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono, marginTop: 2 }}>{c.issuer} · ${c.annual_fee || 0}/yr</div>
                </div>
                <div style={{ fontSize: 18, color: T.accent, marginLeft: 8 }}>+</div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div style={{ fontSize: 12, color: T.textTer, marginTop: 14, textAlign: 'center' }}>
        You can add more or edit opened dates anytime in Profile.
      </div>
    </StepShell>
  );
}

function DoneStep({ T, draft }) {
  const score = draft.credit_score_known === false ? 'Not provided (we\'ll estimate)' : draft.credit_score;
  const income = draft.annual_income ? `$${draft.annual_income.toLocaleString()}/yr` : 'Not provided';
  const goalLabel = { travel: 'Travel', cashback: 'Cashback', both: 'Travel + Cashback' }[draft.goal] || '—';
  const stageLabel = { student: 'Student', working: 'Working professional', established: 'Experienced' }[draft.user_type] || '—';
  const totalSpend = Object.values(draft.monthly_spend || {}).reduce((a, b) => a + (b || 0), 0);
  const heldCount = (draft.held_cards || []).length;

  return (
    <div style={{ textAlign: 'center', padding: '20px 0' }}>
      <div style={{ fontSize: 56, marginBottom: 12, animation: 'pop 0.5s ease-out' }}>✨</div>
      <h1 style={{ fontSize: 36, fontWeight: 900, margin: 0, letterSpacing: '-0.03em', lineHeight: 1.1 }}>
        All set.
      </h1>
      <p style={{ fontSize: 15, color: T.textSec, marginTop: 12, marginBottom: 28, maxWidth: 400, marginLeft: 'auto', marginRight: 'auto' }}>
        Here's what we have. Any of this can be changed anytime in Profile.
      </p>
      <div style={{
        textAlign: 'left', maxWidth: 440, margin: '0 auto',
        background: T.panel, border: `1px solid ${T.border}`, borderRadius: 14, padding: 24,
      }}>
        {[
          ['Goal', goalLabel],
          ['Stage', stageLabel],
          ['Credit score', score],
          ['Income', income],
          ['Monthly spend', `$${totalSpend.toLocaleString()}`],
          ['Cards held', heldCount === 0 ? 'None' : `${heldCount}`],
        ].map(([l, v], i, arr) => (
          <div key={i} style={{ display: 'flex', justifyContent: 'space-between', padding: '10px 0', borderBottom: i < arr.length - 1 ? `1px solid ${T.border}` : 'none' }}>
            <div style={{ fontSize: 13, color: T.textSec }}>{l}</div>
            <div style={{ fontSize: 14, fontWeight: 600 }}>{v}</div>
          </div>
        ))}
      </div>
      <div style={{ marginTop: 20, fontSize: 12, color: T.textTer, lineHeight: 1.5 }}>
        Next: we'll scrape live offers from Doctor of Credit, score ~{heldCount > 0 ? '70+' : '90+'} cards against<br/>
        your profile, and show you the top picks with bonus trend history.
      </div>
    </div>
  );
}

// ── Helpers ──────────────────────────────────────────────────────────

function StepShell({ T, title, subtitle, children }) {
  return (
    <div>
      <h1 style={{ fontSize: 32, fontWeight: 900, margin: '0 0 10px', letterSpacing: '-0.03em', lineHeight: 1.15 }}>{title}</h1>
      {subtitle && <p style={{ fontSize: 14, color: T.textSec, lineHeight: 1.55, margin: '0 0 28px' }}>{subtitle}</p>}
      {children}
    </div>
  );
}

function BigOption({ T, selected, onClick, emoji, title, desc }) {
  return (
    <div onClick={onClick} style={{
      cursor: 'pointer',
      padding: 20,
      borderRadius: 14,
      border: `2px solid ${selected ? T.accent : T.border}`,
      background: selected ? T.accentDim : T.panel,
      display: 'flex', alignItems: 'center', gap: 16,
      transition: 'all 0.15s',
    }}>
      <div style={{ fontSize: 32 }}>{emoji}</div>
      <div style={{ flex: 1 }}>
        <div style={{ fontSize: 17, fontWeight: 700, color: selected ? T.accent : T.text }}>{title}</div>
        <div style={{ fontSize: 13, color: T.textSec, marginTop: 4 }}>{desc}</div>
      </div>
      {selected && (
        <div style={{ width: 24, height: 24, borderRadius: '50%', background: T.accent, display: 'flex', alignItems: 'center', justifyContent: 'center', color: T.bg, fontWeight: 900 }}>
          ✓
        </div>
      )}
    </div>
  );
}

function PrimaryButton({ T, onClick, children }) {
  return (
    <div onClick={onClick} style={{
      cursor: 'pointer',
      padding: '12px 22px', borderRadius: 10,
      background: T.gradAccent, color: T.bg === '#f8f7f4' ? '#fff' : T.bg,
      fontSize: 14, fontWeight: 700,
      boxShadow: `0 6px 24px ${T.accent}40`,
      transition: 'transform 0.1s',
    }}
    onMouseDown={(e) => e.currentTarget.style.transform = 'scale(0.98)'}
    onMouseUp={(e) => e.currentTarget.style.transform = 'scale(1)'}
    onMouseLeave={(e) => e.currentTarget.style.transform = 'scale(1)'}>
      {children}
    </div>
  );
}

function useMemoTheme(isDark) {
  return isDark ? {
    bg: palette.bg, panel: palette.panel, panelSubtle: '#1c1c28',
    border: palette.border, text: palette.text,
    textSec: palette.textSec, textTer: palette.textTer,
    accent: palette.accent, accentDim: palette.accentDim,
    gradAccent: palette.gradAccent, navBg: 'rgba(12,12,20,0.85)',
    red: '#f87171',
  } : {
    bg: palette.bgLight, panel: palette.panelLight, panelSubtle: '#f0efec',
    border: palette.borderLight, text: palette.textLight,
    textSec: palette.textSecLight, textTer: palette.textTerLight,
    accent: palette.accentLight, accentDim: palette.accentDimLight,
    gradAccent: palette.gradAccentLight, navBg: 'rgba(248,247,244,0.85)',
    red: '#dc2626',
  };
}

// ── Gate: checks localStorage + renders Onboarding on first visit ─────

export function OnboardingGate({ children, isDark = false, onSkipFirstRun }) {
  const [done, setDone] = useState(() => {
    try { return localStorage.getItem(STORAGE_DONE_KEY) === 'true'; } catch (_) { return false; }
  });

  // Expose a way to force re-trigger (for "Redo setup" in Profile)
  useEffect(() => {
    window.__cardAgentRestartOnboarding = () => {
      try { localStorage.removeItem(STORAGE_DONE_KEY); } catch (_) {}
      setDone(false);
    };
  }, []);

  if (!done) {
    return (
      <Onboarding
        isDark={isDark}
        onComplete={() => setDone(true)}
        onSkip={() => setDone(true)}
      />
    );
  }
  return children;
}
