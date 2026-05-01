/**
 * LiveRecommendations.jsx — Example: replace hardcoded `recs` array with live data
 *
 * This is a DROP-IN EXAMPLE showing how to fetch recommendations from the
 * card-agent FastAPI backend. Use this pattern to replace the static `recs`
 * array in App.jsx with real data.
 *
 * In App.jsx, replace:
 *     import { useState } from "react";
 *     const recs = [ {...}, {...} ];  // hardcoded
 *
 * With:
 *     import { useState, useEffect } from "react";
 *     import { recommend } from "./api";
 *
 *     const [recs, setRecs] = useState([]);
 *     const [loading, setLoading] = useState(false);
 *
 *     useEffect(() => {
 *       setLoading(true);
 *       recommend(userProfile, "best travel card right now")
 *         .then(r => setRecs(r.all_candidates.filter(c => c.is_valid)))
 *         .finally(() => setLoading(false));
 *     }, []);
 */

import { useState, useEffect } from 'react';
import { recommend, plotUrl } from './api';

// ── Example user profile (wire this to your form / state) ─────────
const DEFAULT_USER = {
  name: 'Demo',
  user_type: 'working',
  credit_score: 740,
  credit_history_years: 3.5,
  monthly_spend: {
    dining: 300,
    grocery: 250,
    travel: 150,
    gas: 80,
    other: 150,
  },
  goal: 'both',
  held_cards: [],
  previously_held_card_ids: [],
};

export default function LiveRecommendations({ user = DEFAULT_USER, query }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const runRecommendation = async (userProfile, userQuery) => {
    setLoading(true);
    setError(null);
    try {
      const result = await recommend(userProfile, userQuery);
      setData(result);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    runRecommendation(user, query || 'What is the best credit card to apply for?');
  }, [user, query]);

  if (loading) {
    return <div style={{ padding: 16 }}>Loading recommendations from card-agent...</div>;
  }

  if (error) {
    return (
      <div style={{ padding: 16, color: '#dc2626' }}>
        Error: {error}
        <br />
        <small>Is the FastAPI backend running at http://localhost:8000?</small>
      </div>
    );
  }

  if (!data) return null;

  const { best_card, all_candidates, wallet_snapshot, simulation, trend_plot_url } = data;

  return (
    <div style={{ padding: 16, fontFamily: 'system-ui, sans-serif' }}>
      <h2>Live Recommendations</h2>

      <section>
        <h3>Wallet Snapshot</h3>
        <ul>
          <li>5/24 Status: {wallet_snapshot.chase_524_status}</li>
          <li>Monthly spend: ${wallet_snapshot.total_monthly_spend.toLocaleString()}</li>
          <li>Active bonus chases: {wallet_snapshot.active_bonus_chases.length}</li>
        </ul>
      </section>

      {best_card && (
        <section>
          <h3>★ Best Card</h3>
          <div
            style={{
              padding: 16,
              border: '2px solid #0f766e',
              borderRadius: 8,
              background: '#f0fdf4',
            }}
          >
            <strong>{best_card.card_name}</strong>
            <div>First-year EV: ${best_card.net_ev.toLocaleString()}</div>
            <div>
              Bonus: {(() => {
                const n = best_card.signup_bonus_points || 0;
                const cur = best_card.signup_bonus_currency || 'points';
                if (cur === 'nights') return `${n} free night${n > 1 ? 's' : ''}`;
                if (cur === '$') return `$${n.toLocaleString()} cash`;
                return `${n.toLocaleString()} points`;
              })()} / ${best_card.annual_fee} annual fee
            </div>
            <div>
              Min spend: ${best_card.min_spend?.toLocaleString()} in{' '}
              {best_card.min_spend_months} months
            </div>
            <p style={{ marginTop: 8, fontStyle: 'italic' }}>{best_card.rationale}</p>
          </div>
        </section>
      )}

      <section>
        <h3>All Candidates ({all_candidates.length})</h3>
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ borderBottom: '1px solid #ccc' }}>
              <th align="left">Card</th>
              <th align="right">EV</th>
              <th align="center">Valid?</th>
              <th align="center">Trend</th>
            </tr>
          </thead>
          <tbody>
            {all_candidates.map((c, i) => (
              <tr key={i} style={{ borderBottom: '1px solid #eee' }}>
                <td>{c.card_name}</td>
                <td align="right">${c.net_ev.toLocaleString()}</td>
                <td align="center">{c.is_valid ? '✓' : '✗'}</td>
                <td align="center">
                  {c.trend?.is_at_high
                    ? '★ ALL-TIME HIGH'
                    : c.trend
                    ? `${c.trend.current?.toLocaleString()} / high ${c.trend.all_time_high?.toLocaleString()}`
                    : '—'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {simulation?.optimal_path && (
        <section>
          <h3>Optimal Application Path (6 months)</h3>
          <ol>
            {simulation.optimal_path.map((step, i) => (
              <li key={i}>
                Month {step.month}: {step.card_name} (cum. EV: ${step.cumulative_ev?.toLocaleString()})
              </li>
            ))}
          </ol>
        </section>
      )}

      {trend_plot_url && (
        <section>
          <h3>Bonus Trends</h3>
          <img src={trend_plot_url} alt="Bonus trend plot" style={{ maxWidth: '100%' }} />
        </section>
      )}
    </div>
  );
}
