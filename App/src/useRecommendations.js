/**
 * useRecommendations.js — React hook for live /recommend API calls
 *
 * Fetches recommendations from the card-agent backend and transforms
 * them into the shape the existing `recs` UI expects:
 *   { rank, name, fit, bonusVal, fee, spend, urgency, reasoning, plan, trend }
 */

import { useState, useEffect } from 'react';
import { recommend, rankCards, simulate } from './api';

// ── Module-level response cache ─────────────────────────────────────
// Tab switches re-mount the Next Card component, which re-runs every
// hook's useEffect. Without a cache, each return visit fires /recommend
// (10-15s LLM) and /simulate (2-5s) again even though nothing changed.
// Keys are JSON.stringify of all deps; entries live until the user
// profile / query / model changes.
const _recCache = new Map();
const _topCache = new Map();
const _simCache = new Map();
// 1-hour TTL — cache is invalidated automatically when the user profile,
// query, or model changes (those are part of the cache key).
const CACHE_TTL_MS = 60 * 60 * 1000;

// localStorage backing — survives browser reloads. Without this, every
// full-page refresh re-fires /recommend (~10s LLM) even when nothing
// about the user changed.
// Prefix includes a version tag — bump it when the cache shape changes
// or when we need to invalidate all pre-existing cached responses
// (e.g. after fixing a bug where empty responses got cached).
const LS_PREFIX = 'card-agent-cache:v2:';
function _lsKey(store, key) {
  const tag = store === _recCache ? 'rec' : store === _topCache ? 'top' : 'sim';
  return `${LS_PREFIX}${tag}:${_hash(key)}`;
}
function _hash(s) {
  // Tiny non-cryptographic hash so keys fit nicely in localStorage
  let h = 0;
  for (let i = 0; i < s.length; i++) h = ((h << 5) - h + s.charCodeAt(i)) | 0;
  return h.toString(36);
}

function _cacheGet(store, key) {
  let e = store.get(key);
  if (!e) {
    // Fall back to localStorage (e.g. after a page reload)
    try {
      const raw = localStorage.getItem(_lsKey(store, key));
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && Date.now() - parsed.t <= CACHE_TTL_MS) {
          store.set(key, parsed);  // hydrate in-memory
          e = parsed;
        }
      }
    } catch (_) {}
  }
  if (!e) return null;
  if (Date.now() - e.t > CACHE_TTL_MS) {
    store.delete(key);
    try { localStorage.removeItem(_lsKey(store, key)); } catch (_) {}
    return null;
  }
  return e.v;
}
function _cacheSet(store, key, v) {
  const entry = { v, t: Date.now() };
  store.set(key, entry);
  try { localStorage.setItem(_lsKey(store, key), JSON.stringify(entry)); } catch (_) {}
}

// Optional dev indicator — set `window.__cardAgentCacheLog = true` in the
// console to see cache hits/misses logged from every hook.
function _log(kind, key, hit) {
  if (typeof window !== 'undefined' && window.__cardAgentCacheLog) {
    console.log(`[cache ${kind}] ${hit ? 'HIT ✓' : 'MISS → fetch'} ${key.slice(0, 80)}`);
  }
}

// Public helper — clear all caches (used after a profile reset, etc.)
// Wipes both the in-memory Maps AND the localStorage mirror so the next
// /recommend call re-fetches fresh data.
export function clearRecommendationCache() {
  _recCache.clear(); _topCache.clear(); _simCache.clear();
  try {
    const toRemove = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (k && k.startsWith(LS_PREFIX)) toRemove.push(k);
    }
    toRemove.forEach((k) => localStorage.removeItem(k));
  } catch (_) {}
}

// Blank starting profile — filled in by onboarding or Profile form
// Nothing is pre-populated so fresh users don't confuse defaults with real data
export const DEFAULT_USER = {
  name: '',
  user_type: 'working',
  credit_score: 0,
  credit_score_known: false,   // triggers "I don't know" UX by default
  annual_income: 0,
  credit_history_years: 0,
  monthly_spend: {},
  goal: 'both',
  has_business: false,              // governs business-card eligibility
  max_annual_fee_pref: null,        // max annual fee user will consider; null = no cap
  travel_frequency: null,            // "rarely" | "occasional" | "frequent"
  held_cards: [],
  previously_held_card_ids: [],
};

// Format a card's signup bonus honestly based on its currency.
// card shape: { signup_bonus_points, signup_bonus_currency }
// mode: "short" for compact card rows ("100k", "3 nights"),
//       "full" for stat cells ("100,000 pts", "3 free nights", "$200 cash")
export function formatBonus(card, mode = 'short') {
  const n = card?.signup_bonus_points || 0;
  if (!n) return '—';
  const cur = card?.signup_bonus_currency || 'points';
  if (cur === 'nights') {
    return mode === 'short'
      ? `${n} night${n > 1 ? 's' : ''}`
      : `${n} free night${n > 1 ? 's' : ''}`;
  }
  if (cur === '$') {
    return mode === 'short'
      ? `$${n.toLocaleString()}`
      : `$${n.toLocaleString()} cash`;
  }
  // points / miles
  if (mode === 'short') {
    return n >= 1000 ? `${(n / 1000).toFixed(0)}k` : `${n}`;
  }
  return `${n.toLocaleString()} pts`;
}

// If the user doesn't know their score, estimate based on type + income + history
export function estimateCreditScore(user) {
  if (user.credit_score_known && user.credit_score) return user.credit_score;
  // Simple heuristic — only used when user skips the field
  let score = 680;  // safe middle
  if (user.user_type === 'student') score = 670;
  else if (user.user_type === 'established' || (user.credit_history_years || 0) >= 5) score = 760;
  else if (user.user_type === 'working') score = 720;
  // Nudge up for high income (proxy for utilization/payment history)
  if ((user.annual_income || 0) >= 100000) score += 10;
  return score;
}

// Transform API candidate → UI rec shape
function candidateToRec(candidate, index) {
  const trend = candidate.trend || {};
  const fit = Math.min(100, Math.round((candidate.net_ev || 0) / 30));

  // Urgency = trend signal
  let urgency = '';
  if (trend.is_at_high) {
    urgency = 'At all-time high — apply now';
  } else if (trend.current && trend.all_time_high && trend.current >= trend.all_time_high * 0.9) {
    urgency = 'Near all-time high';
  } else if (trend.current && trend.average && trend.current < trend.average) {
    urgency = 'Below average bonus — consider waiting';
  }

  // Reasoning = rationale + trend context
  const trendLine = trend.current
    ? ` Historical context: current ${trend.current.toLocaleString()} vs high ${trend.all_time_high?.toLocaleString() || '?'} (${trend.observations || 0} obs).`
    : '';
  const reasoning = (candidate.rationale || '') + trendLine;

  // Plan = violations as blockers, warnings as considerations, otherwise generic steps
  const plan = [];
  if (candidate.violations?.length) {
    for (const v of candidate.violations) {
      plan.push(`Blocker: ${v.rule_name} — ${v.message}`);
    }
  } else if (candidate.warnings?.length) {
    for (const w of candidate.warnings) {
      plan.push(`Watch out: ${w.rule_name} — ${w.message}`);
    }
    plan.push('Apply when comfortable with the warnings above');
  } else {
    plan.push('All constraints clear — ready to apply');
    if (trend.is_at_high) plan.push('Done: At all-time-high bonus');
  }

  return {
    rank: index + 1,
    name: candidate.card_name || candidate.card_id,
    cardId: candidate.card_id,
    fit,
    bonusVal: `~$${Math.round(candidate.net_ev || 0).toLocaleString()}`,
    fee: candidate.annual_fee != null ? `$${candidate.annual_fee.toFixed(0)}/yr` : '?',
    spend: candidate.min_spend ? `$${(candidate.min_spend / 1000).toFixed(0)}K / ${candidate.min_spend_months || 3}mo` : 'No min',
    urgency,
    reasoning,
    plan,
    trend,
    isValid: candidate.is_valid,
    violations: candidate.violations || [],
    warnings: candidate.warnings || [],
  };
}

// Strip UI-only fields + plug in estimated score when user marked it unknown
function prepareUserForBackend(user) {
  const clean = { ...user };
  if (user.credit_score_known === false) {
    clean.credit_score = estimateCreditScore(user);
  }
  delete clean.credit_score_known;
  // annual_income is UI-only for now (backend doesn't consume it)
  delete clean.annual_income;
  // Defaults for optional fields added in later onboarding revisions.
  // Legacy profiles saved before these fields existed have them as
  // `undefined`, which would drop from JSON.stringify and produce a
  // different cache key than a user who's gone through onboarding —
  // causing spurious cache misses or stale data.
  if (clean.has_business === undefined) clean.has_business = false;
  if (clean.max_annual_fee_pref === undefined) clean.max_annual_fee_pref = null;
  if (clean.travel_frequency === undefined) clean.travel_frequency = null;
  return clean;
}

// ── Top-N ranked cards hook (fast, no LLM) ─────────────────────────
export function useTopCards(user = DEFAULT_USER, topK = 10) {
  const userKey = JSON.stringify(user);
  const cacheKey = `${userKey}::${topK}`;
  const cached = _cacheGet(_topCache, cacheKey);
  const [cards, setCards] = useState(cached?.top || []);
  const [total, setTotal] = useState(cached?.total || 0);
  const [filteredOut, setFilteredOut] = useState(cached?.filteredOut || []);
  // loading only on first fetch for this key; cache hits render instantly
  const [loading, setLoading] = useState(!cached);
  const [error, setError] = useState(null);

  useEffect(() => {
    const hit = _cacheGet(_topCache, cacheKey);
    _log('top', cacheKey, !!hit);
    if (hit) {
      setCards(hit.top); setTotal(hit.total); setFilteredOut(hit.filteredOut);
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    rankCards(prepareUserForBackend(user), { topK })
      .then((r) => {
        if (cancelled) return;
        const payload = { top: r.top || [], total: r.total_evaluated || 0, filteredOut: r.filtered_out || [] };
        _cacheSet(_topCache, cacheKey, payload);
        setCards(payload.top); setTotal(payload.total); setFilteredOut(payload.filteredOut);
      })
      .catch((e) => {
        if (cancelled) return;
        setError(e.message || String(e));
      })
      .finally(() => { if (!cancelled) setLoading(false); });

    return () => { cancelled = true; };
  }, [cacheKey]);

  return { cards, total, filteredOut, loading, error };
}


/**
 * Main recommendations hook — FAST path by default.
 * Skips the expensive simulator + plot generation. Call useSimulation()
 * separately from screens that actually need the multi-card decision tree.
 *
 * @param opts.includeSimulation — opt in to get simulation in fullResponse
 * @param opts.includePlot — opt in to get a trend_plot_url
 */
export function useRecommendations(
  user = DEFAULT_USER,
  query = 'What is the best credit card to apply for right now?',
  { model = null, includeSimulation = false, includePlot = false } = {}
) {
  const cacheKey = JSON.stringify({ u: user, q: query, m: model, s: includeSimulation, p: includePlot });
  const cached = _cacheGet(_recCache, cacheKey);
  const [recs, setRecs] = useState(cached?.recs || null);
  const [fullResponse, setFullResponse] = useState(cached?.fullResponse || null);
  const [loading, setLoading] = useState(!cached);
  const [error, setError] = useState(null);

  useEffect(() => {
    const hit = _cacheGet(_recCache, cacheKey);
    _log('rec', cacheKey, !!hit);
    if (hit) {
      setRecs(hit.recs); setFullResponse(hit.fullResponse);
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);

    recommend(prepareUserForBackend(user), query, { model, includeSimulation, includePlot })
      .then((r) => {
        if (cancelled) return;
        const validCandidates = (r.all_candidates || []).filter((c) => c.is_valid);
        validCandidates.sort((a, b) => (b.net_ev || 0) - (a.net_ev || 0));
        const transformedRecs = validCandidates.slice(0, 5).map(candidateToRec);
        // Only cache SUCCESSFUL responses. If the planner failed (returned
        // 0 candidates, or planner_status != 'ok'), don't poison the cache
        // with an empty response — next visit should retry.
        const okToCache = (r.planner_status === 'ok' || r.planner_status == null)
                          && transformedRecs.length > 0;
        if (okToCache) {
          _cacheSet(_recCache, cacheKey, { recs: transformedRecs, fullResponse: r });
        }
        setRecs(transformedRecs);
        setFullResponse(r);
      })
      .catch((e) => {
        if (cancelled) return;
        console.error('[useRecommendations]', e);
        setError(e.message || String(e));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => { cancelled = true; };
  }, [cacheKey]);

  return { recs, fullResponse, loading, error };
}

/**
 * Dedicated multi-card simulation hook.
 * Call this only from screens that actually display the decision tree
 * or optimal-path timeline (NextCardScreen's Multi-Card Plan section).
 */
export function useSimulation(user = DEFAULT_USER, { horizonMonths = 6, maxApps = 3, topKPerStep = 3, forceFirstCardId = null, enabled = true } = {}) {
  // Cache key includes forceFirstCardId so pinning different cards
  // produces distinct cached simulations (cheap to toggle back).
  const cacheKey = JSON.stringify({ u: user, h: horizonMonths, m: maxApps, k: topKPerStep, f: forceFirstCardId });
  const cached = enabled ? _cacheGet(_simCache, cacheKey) : null;
  const [simulation, setSimulation] = useState(cached || null);
  const [loading, setLoading] = useState(enabled && !cached);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!enabled) return;
    const hit = _cacheGet(_simCache, cacheKey);
    _log('sim', cacheKey, !!hit);
    if (hit) { setSimulation(hit); setLoading(false); return; }
    let cancelled = false;
    setLoading(true);
    setError(null);
    simulate(prepareUserForBackend(user), { horizonMonths, maxApps, topKPerStep, forceFirstCardId })
      .then((s) => {
        if (cancelled) return;
        _cacheSet(_simCache, cacheKey, s);
        setSimulation(s);
      })
      .catch((e) => { if (!cancelled) setError(e.message || String(e)); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [cacheKey, enabled]);

  return { simulation, loading, error };
}
