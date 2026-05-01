/**
 * api.js — Client for card-agent FastAPI backend
 *
 * The Vite dev server proxies /api/* → http://localhost:8000/*
 * (see vite.config.js)
 *
 * Usage:
 *   import { recommend, getCards, getTrend } from './api';
 *   const result = await recommend(userProfile, "best travel card");
 */

const API_BASE = '/api';

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json();
}

// ── Health ───────────────────────────────────────────────────────────

export async function healthCheck() {
  return request('/health');
}

export async function getModels() {
  return request('/models');
}

export async function getStatus() {
  return request('/status');
}

export async function triggerRefresh() {
  return request('/admin/refresh', { method: 'POST' });
}

// ── Cards ────────────────────────────────────────────────────────────

export async function getCards() {
  return request('/cards');
}

export async function getCard(cardId) {
  return request(`/cards/${encodeURIComponent(cardId)}`);
}

// ── Trends ───────────────────────────────────────────────────────────

export async function getTrendsSummary() {
  return request('/trends');
}

export async function getTrend(cardName) {
  return request(`/trends/${encodeURIComponent(cardName)}`);
}

export function plotUrl(filename = 'latest') {
  return `${API_BASE}/plot/${encodeURIComponent(filename)}`;
}

// ── RAG query ────────────────────────────────────────────────────────

export async function queryRag(query, { topK = 5, checkDate = null } = {}) {
  return request('/query', {
    method: 'POST',
    body: JSON.stringify({ query, top_k: topK, check_date: checkDate }),
  });
}

// ── Recommendation ───────────────────────────────────────────────────

/**
 * Run the full recommendation pipeline.
 *
 * @param {Object} user - UserProfileIn (see api.py)
 * @param {string} query - user's natural-language query
 * @returns {Promise<Object>} - { best_card, all_candidates, wallet_snapshot, simulation, reminders, trend_plot_url }
 */
export async function recommend(user, query, { model = null, includeSimulation = false, includePlot = false } = {}) {
  return request('/recommend', {
    method: 'POST',
    body: JSON.stringify({
      user, query,
      model,
      include_simulation: includeSimulation,
      include_plot: includePlot,
    }),
  });
}

/**
 * Run just the multi-card simulation (decision tree + optimal path).
 * Call this only when the Next Card tab's "Multi-Card Plan" is actually visible.
 */
export async function simulate(user, { horizonMonths = 6, maxApps = 3, topKPerStep = 3, forceFirstCardId = null } = {}) {
  return request('/simulate', {
    method: 'POST',
    body: JSON.stringify({
      user,
      horizon_months: horizonMonths,
      max_apps: maxApps,
      top_k_per_step: topKPerStep,
      force_first_card_id: forceFirstCardId,
    }),
  });
}

/**
 * Rank ALL cards by EV for a user (fast, no LLM).
 * Used for top-10 listing when /recommend returns only 3-5 candidates.
 */
export async function rankCards(user, { topK = 10, includeInvalid = false } = {}) {
  return request('/rank', {
    method: 'POST',
    body: JSON.stringify({ user, top_k: topK, include_invalid: includeInvalid }),
  });
}

// ── Demo users ───────────────────────────────────────────────────────

export async function getDemoUsers() {
  return request('/users/demo');
}
