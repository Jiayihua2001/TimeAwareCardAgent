/**
 * ProfileForm.jsx — User profile input for personalized recommendations
 *
 * Captures the minimum viable info the backend needs:
 *   - credit score, history
 *   - monthly spend by category
 *   - goal (travel / cashback / both)
 *   - held cards (simplified list)
 */

import { useState, useEffect } from 'react';
import { DEFAULT_USER } from './useRecommendations.js';
import { getCards } from './api.js';

const fontMain = "'Satoshi', 'SF Pro Display', sans-serif";
const fontMono = "'JetBrains Mono', monospace";

const PROFILE_STORAGE_KEY = 'card-agent-user-profile';

function loadSavedProfile() {
  try {
    const raw = localStorage.getItem(PROFILE_STORAGE_KEY);
    if (raw) return JSON.parse(raw);
  } catch (_) {}
  return null;
}

function saveProfile(profile) {
  try {
    localStorage.setItem(PROFILE_STORAGE_KEY, JSON.stringify(profile));
  } catch (_) {}
}

export default function ProfileForm({ theme: T, onSubmit, onClose }) {
  const initial = loadSavedProfile() || DEFAULT_USER;
  const [user, setUser] = useState(initial);
  const [spend, setSpend] = useState(initial.monthly_spend);
  const [query, setQuery] = useState('What is the best credit card to apply for right now?');

  const update = (k, v) => setUser({ ...user, [k]: v });
  const updateSpend = (k, v) => {
    const n = { ...spend, [k]: Number(v) || 0 };
    setSpend(n);
  };

  const handleSubmit = () => {
    const profile = { ...user, monthly_spend: spend };
    saveProfile(profile);
    onSubmit(profile, query);
  };

  const inputStyle = {
    width: '100%',
    padding: '10px 12px',
    borderRadius: 8,
    border: `1px solid ${T.cardBorder}`,
    background: T.inputBg,
    color: T.text,
    fontSize: 14,
    fontFamily: fontMain,
    boxSizing: 'border-box',
  };
  const labelStyle = {
    fontSize: 11,
    color: T.textTer,
    fontFamily: fontMono,
    textTransform: 'uppercase',
    letterSpacing: '0.1em',
    marginBottom: 6,
    display: 'block',
  };
  const row = { marginBottom: 14 };

  return (
    <div style={{ padding: '0 16px 24px', overflowY: 'auto', height: 'calc(100% - 52px)' }}>
      <div style={{ padding: '16px 0 8px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div style={{ fontSize: 24, fontWeight: 700, color: T.text, fontFamily: fontMain, letterSpacing: '-0.03em' }}>Your Profile</div>
        {onClose && (
          <div onClick={onClose} style={{ cursor: 'pointer', fontSize: 20, color: T.textTer, padding: 4 }}>×</div>
        )}
      </div>
      <div style={{ fontSize: 12, color: T.textSec, fontFamily: fontMain, marginBottom: 16, lineHeight: 1.5 }}>
        Tell us about yourself so we can personalize recommendations. Saved to this device only.
      </div>

      {/* Credit info — credit_score is optional */}
      <div style={row}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
          <label style={labelStyle}>Credit Score</label>
          <label style={{ fontSize: 11, color: T.textSec, fontFamily: fontMain, cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 6 }}>
            <input
              type="checkbox"
              checked={user.credit_score_known === false}
              onChange={(e) => update('credit_score_known', !e.target.checked)}
              style={{ accentColor: T.accent }}
            />
            I don't know yet
          </label>
        </div>
        <input
          type="number" min="0" max="850"
          value={user.credit_score || ''}
          disabled={user.credit_score_known === false}
          onChange={(e) => update('credit_score', Number(e.target.value) || 0)}
          placeholder="e.g. 720"
          style={{ ...inputStyle, opacity: user.credit_score_known === false ? 0.5 : 1 }}
        />
        {user.credit_score_known === false ? (
          <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMain, marginTop: 6, lineHeight: 1.4 }}>
            We'll estimate based on your user type + income. Check your real score free at{' '}
            <span style={{ color: T.accent, textDecoration: 'underline' }}>creditkarma.com</span>,{' '}
            <span style={{ color: T.accent, textDecoration: 'underline' }}>Experian</span>, or{' '}
            your bank's app.
          </div>
        ) : (
          <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMain, marginTop: 4 }}>
            FICO 8 or VantageScore. 670+ opens most cards; 740+ for premium.
          </div>
        )}
      </div>

      <div style={row}>
        <label style={labelStyle}>Annual Income (pre-tax, USD)</label>
        <input
          type="number" min="0" step="1000"
          value={user.annual_income || ''}
          onChange={(e) => update('annual_income', Number(e.target.value) || 0)}
          placeholder="Optional — helps estimate approval odds"
          style={inputStyle}
        />
        <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMain, marginTop: 4 }}>
          Required by issuers; many premium cards want $30K+. We keep this on your device only.
        </div>
      </div>

      <div style={row}>
        <label style={labelStyle}>Credit History (years)</label>
        <input
          type="number" min="0" step="0.5"
          value={user.credit_history_years}
          onChange={(e) => update('credit_history_years', Number(e.target.value) || 0)}
          style={inputStyle}
        />
      </div>

      <div style={row}>
        <label style={labelStyle}>User Type</label>
        <div style={{ display: 'flex', gap: 8 }}>
          {['student', 'working', 'established'].map((t) => (
            <div key={t}
              onClick={() => update('user_type', t)}
              style={{
                flex: 1, padding: '10px 8px', borderRadius: 8, textAlign: 'center',
                cursor: 'pointer', fontSize: 13, fontWeight: 600, fontFamily: fontMain,
                background: user.user_type === t ? T.accentDim : T.inputBg,
                color: user.user_type === t ? T.accent : T.textSec,
                border: `1px solid ${user.user_type === t ? T.accent : T.cardBorder}`,
                textTransform: 'capitalize',
              }}>
              {t}
            </div>
          ))}
        </div>
      </div>

      <div style={row}>
        <label style={labelStyle}>Goal</label>
        <div style={{ display: 'flex', gap: 8 }}>
          {[['travel', 'Travel'], ['cashback', 'Cashback'], ['both', 'Both']].map(([v, l]) => (
            <div key={v}
              onClick={() => update('goal', v)}
              style={{
                flex: 1, padding: '10px 8px', borderRadius: 8, textAlign: 'center',
                cursor: 'pointer', fontSize: 13, fontWeight: 600, fontFamily: fontMain,
                background: user.goal === v ? T.accentDim : T.inputBg,
                color: user.goal === v ? T.accent : T.textSec,
                border: `1px solid ${user.goal === v ? T.accent : T.cardBorder}`,
              }}>
              {l}
            </div>
          ))}
        </div>
      </div>

      {/* Monthly spend */}
      <div style={{ fontSize: 12, fontWeight: 600, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase', letterSpacing: '0.1em', marginTop: 20, marginBottom: 10 }}>
        Monthly Spend — ${Object.values(spend).reduce((a, b) => a + (b || 0), 0).toLocaleString()}/mo
      </div>

      {[
        ['dining', 'Dining'],
        ['grocery', 'Grocery'],
        ['travel', 'Travel'],
        ['gas', 'Gas'],
        ['streaming', 'Streaming'],
        ['rent', 'Rent'],
        ['other', 'Other'],
      ].map(([k, label]) => (
        <div key={k} style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
          <div style={{ flex: '0 0 80px', fontSize: 13, color: T.textSec, fontFamily: fontMain }}>{label}</div>
          <div style={{ color: T.textTer, fontFamily: fontMono, fontSize: 13 }}>$</div>
          <input
            type="number" min="0" step="10"
            value={spend[k] || 0}
            onChange={(e) => updateSpend(k, e.target.value)}
            style={{ ...inputStyle, padding: '8px 10px' }}
          />
        </div>
      ))}

      {/* Query */}
      <div style={{ marginTop: 20, ...row }}>
        <label style={labelStyle}>What are you looking for?</label>
        <textarea
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          rows={3}
          style={{ ...inputStyle, resize: 'vertical' }}
        />
      </div>

      {/* Held cards editor */}
      <HeldCardsEditor
        T={T}
        labelStyle={labelStyle}
        inputStyle={inputStyle}
        heldCards={user.held_cards || []}
        onChange={(held) => update('held_cards', held)}
      />

      {/* Submit */}
      <div
        onClick={handleSubmit}
        style={{
          marginTop: 20, padding: '14px 16px', borderRadius: 12,
          background: T.gradAccent, color: T.chatUserText,
          textAlign: 'center', fontWeight: 700, fontSize: 15,
          fontFamily: fontMain, cursor: 'pointer',
        }}>
        Get Personalized Recommendations
      </div>
      <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono, textAlign: 'center', marginTop: 8 }}>
        Live call to RAG + LLM + verifier (may take 5-15s)
      </div>

      {/* Re-run onboarding */}
      <div
        onClick={() => {
          if (typeof window !== 'undefined' && window.__cardAgentRestartOnboarding) {
            window.__cardAgentRestartOnboarding();
          }
        }}
        style={{
          marginTop: 24, padding: '10px 14px', borderRadius: 10,
          border: `1px solid ${T.cardBorder}`,
          color: T.textSec, textAlign: 'center',
          fontSize: 12, fontFamily: fontMain, cursor: 'pointer',
        }}>
        Redo onboarding walkthrough
      </div>
    </div>
  );
}


// ── Held Cards Editor ────────────────────────────────────────────────

function HeldCardsEditor({ T, labelStyle, inputStyle, heldCards, onChange }) {
  const [catalog, setCatalog] = useState(null);
  const [loadErr, setLoadErr] = useState(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [filter, setFilter] = useState('');

  useEffect(() => {
    getCards()
      .then(setCatalog)
      .catch((e) => setLoadErr(e.message || String(e)));
  }, []);

  const removeCard = (cardId) => {
    onChange(heldCards.filter((c) => c.card_id !== cardId));
  };

  const updateOpenedDate = (cardId, newDate) => {
    onChange(heldCards.map((c) => c.card_id === cardId ? { ...c, opened_date: newDate } : c));
  };

  const addCard = (card) => {
    if (heldCards.find((c) => c.card_id === card.card_id)) {
      setPickerOpen(false);
      return;
    }
    const today = new Date().toISOString().slice(0, 10);
    onChange([
      ...heldCards,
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
    setPickerOpen(false);
    setFilter('');
  };

  const filteredCatalog = catalog
    ? catalog.filter((c) =>
        !filter ||
        c.name.toLowerCase().includes(filter.toLowerCase()) ||
        c.issuer.toLowerCase().includes(filter.toLowerCase())
      ).slice(0, 20)
    : [];

  // Count toward 5/24 (approximate — assumes all personal cards count)
  const now = new Date();
  const cutoff = new Date(now.getFullYear() - 2, now.getMonth(), now.getDate());
  const count524 = heldCards.filter((c) => {
    const opened = new Date(c.opened_date);
    return opened >= cutoff;
  }).length;
  const slotsOpen = Math.max(0, 5 - count524);

  return (
    <div style={{ marginBottom: 14 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
        <label style={labelStyle}>Cards you already hold</label>
        <div style={{ fontSize: 10, fontFamily: fontMono, color: slotsOpen === 0 ? T.red : T.accent, fontWeight: 700 }}>
          {count524}/24 · {slotsOpen} SLOT{slotsOpen !== 1 ? 'S' : ''} OPEN
        </div>
      </div>

      {/* Card list */}
      {heldCards.length === 0 ? (
        <div style={{ padding: '12px 14px', borderRadius: 10, border: `1px dashed ${T.cardBorder}`, background: T.inputBg, fontSize: 13, color: T.textTer, fontFamily: fontMain, textAlign: 'center' }}>
          No cards added yet
        </div>
      ) : (
        heldCards.map((c) => (
          <div key={c.card_id} style={{ padding: '10px 12px', borderRadius: 10, border: `1px solid ${T.cardBorder}`, background: T.inputBg, marginBottom: 6 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 13, fontWeight: 700, color: T.text, fontFamily: fontMain, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {c.card_name}
                </div>
                <div style={{ fontSize: 11, color: T.textTer, fontFamily: fontMono, marginTop: 2 }}>{c.issuer}</div>
              </div>
              <div
                onClick={() => removeCard(c.card_id)}
                style={{ cursor: 'pointer', fontSize: 18, color: T.red, padding: '0 4px', fontWeight: 700 }}
                title="Remove">
                ×
              </div>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 6 }}>
              <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, textTransform: 'uppercase' }}>Opened</div>
              <input
                type="date"
                value={c.opened_date}
                onChange={(e) => updateOpenedDate(c.card_id, e.target.value)}
                style={{ ...inputStyle, padding: '4px 8px', fontSize: 12, flex: 1 }}
              />
            </div>
          </div>
        ))
      )}

      {/* Add button / picker */}
      {!pickerOpen ? (
        <div
          onClick={() => setPickerOpen(true)}
          style={{
            marginTop: 8, padding: '10px', borderRadius: 10,
            border: `1px dashed ${T.accent}`, color: T.accent,
            textAlign: 'center', cursor: 'pointer',
            fontSize: 13, fontWeight: 600, fontFamily: fontMain,
          }}>
          + Add card
        </div>
      ) : (
        <div style={{ marginTop: 8, padding: 10, borderRadius: 10, border: `1px solid ${T.accent}`, background: T.inputBg }}>
          <div style={{ display: 'flex', gap: 6, marginBottom: 8 }}>
            <input
              type="text"
              placeholder="Search cards…"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              autoFocus
              style={{ ...inputStyle, padding: '6px 10px', fontSize: 13, flex: 1 }}
            />
            <div onClick={() => { setPickerOpen(false); setFilter(''); }} style={{ cursor: 'pointer', padding: '6px 10px', fontSize: 13, color: T.textSec, fontFamily: fontMain }}>Cancel</div>
          </div>

          {!catalog && !loadErr && (
            <div style={{ padding: 10, fontSize: 12, color: T.textTer, fontFamily: fontMono, textAlign: 'center' }}>Loading catalog…</div>
          )}
          {loadErr && (
            <div style={{ padding: 10, fontSize: 12, color: T.red, fontFamily: fontMono, textAlign: 'center' }}>Could not load card catalog</div>
          )}

          {filteredCatalog.length > 0 && (
            <div style={{ maxHeight: 240, overflowY: 'auto' }}>
              {filteredCatalog.map((c) => (
                <div
                  key={c.card_id}
                  onClick={() => addCard(c)}
                  style={{
                    padding: '8px 10px', borderRadius: 6, cursor: 'pointer',
                    display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                    borderBottom: `1px solid ${T.cardBorder}`,
                  }}>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 12, fontWeight: 600, color: T.text, fontFamily: fontMain, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.name}</div>
                    <div style={{ fontSize: 10, color: T.textTer, fontFamily: fontMono, marginTop: 1 }}>{c.issuer} · ${c.annual_fee || 0}/yr</div>
                  </div>
                  <div style={{ fontSize: 13, color: T.accent, marginLeft: 8 }}>+</div>
                </div>
              ))}
            </div>
          )}
          {catalog && filteredCatalog.length === 0 && filter && (
            <div style={{ padding: 10, fontSize: 12, color: T.textTer, fontFamily: fontMono, textAlign: 'center' }}>No match for "{filter}"</div>
          )}
        </div>
      )}
    </div>
  );
}
