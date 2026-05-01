/**
 * TrendChart.jsx — Compact inline SVG bonus trend chart
 *
 * Lazy-loads trend data for a single card from /api/trends/{card_name}
 * and renders a step chart showing bonus history with:
 *   - All-time high dashed line (red)
 *   - Average dotted line (gray)
 *   - Current value dot at the right edge
 *   - Verdict badge ("AT ALL-TIME HIGH" / "Below avg — Wait" / etc.)
 */

import { useState, useEffect } from 'react';
import { getTrend } from './api';

export default function TrendChart({ cardName, theme: T, height = 110 }) {
  const [trend, setTrend] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!cardName) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    getTrend(cardName)
      .then((t) => { if (!cancelled) setTrend(t); })
      .catch((e) => { if (!cancelled) setError(e.message || String(e)); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [cardName]);

  if (loading) {
    return (
      <div style={{ padding: 12, fontSize: 11, color: T.textTer, fontFamily: "'JetBrains Mono', monospace", textAlign: 'center', background: T.shimmerSub, borderRadius: 8 }}>
        Loading trend history…
      </div>
    );
  }

  if (error || !trend || !trend.data_points || trend.data_points.length < 2) {
    return (
      <div style={{ padding: 10, fontSize: 11, color: T.textTer, fontFamily: "'JetBrains Mono', monospace", background: T.shimmerSub, borderRadius: 8 }}>
        {error ? `No trend data for "${cardName}"` : 'Not enough history to plot'}
      </div>
    );
  }

  // Parse "YYYY-MM" (or full ISO) dates to epoch ms for a real time axis.
  const parseDate = (s) => {
    if (!s) return 0;
    const parts = String(s).split('-');
    const y = parseInt(parts[0], 10) || 1970;
    const m = parseInt(parts[1], 10) || 1;
    const d = parseInt(parts[2], 10) || 1;
    return Date.UTC(y, m - 1, d);
  };
  // Y-axis unit decision is PER-CARD:
  //   - If any observation in the card's history is nights/cash → Y-axis
  //     is USD throughout. Historical point observations get converted
  //     to USD (points × cpp / 100) so the series stays on one scale.
  //   - If every observation is points/miles → Y-axis stays in points.
  // Mixing units on a single axis would produce a visual cliff between
  // "100,000 points" and "5 nights ($1,925)" — meaningless scale.
  const hasNonPointObs = trend.data_points.some(
    (p) => p.bonus_currency === 'nights' || p.bonus_currency === '$'
  );
  const axisIsUsd = hasNonPointObs;

  const pointYValue = (p) => {
    if (axisIsUsd) return p.bonus_value_usd || 0;
    return p.bonus_points || 0;
  };

  const points = trend.data_points
    .map((p) => ({
      date: p.date,
      t: parseDate(p.date),
      bonus: pointYValue(p),
      raw: p.bonus_points || 0,
      currency: p.bonus_currency || 'points',
    }))
    .sort((a, b) => a.t - b.t);

  const values = points.map((p) => p.bonus);
  const high = Math.max(...values);
  const low = Math.min(...values);
  const avg = values.reduce((a, b) => a + b, 0) / values.length;
  const curr = values[values.length - 1];
  const currIsUsd = axisIsUsd;
  // Compute is_at_high from the Y-axis values we're actually plotting.
  // Backend's trend.is_at_high uses raw bonus_points which mis-compares
  // across currencies (5 nights < 100K points numerically, even though
  // 5 nights is worth more). Use local USD-aware high for correctness.
  const isAtHigh = curr >= high * 0.99;

  // Viewbox setup
  const W = 320, H = height, padLeft = 40, padRight = 8, padTop = 8, padBottom = 20;
  const plotW = W - padLeft - padRight, plotH = H - padTop - padBottom;
  const yMax = high * 1.1;
  const yMin = Math.max(0, low * 0.9);
  // Real time axis: x scales with actual elapsed time between data points.
  // Extend the right edge to "today" so a stale series shows a flat line
  // to the present instead of ending at the last refresh.
  const tMin = points[0].t;
  const tMax = Math.max(points[points.length - 1].t, Date.now());
  const tSpan = Math.max(1, tMax - tMin);
  const xToPx = (t) => padLeft + ((t - tMin) / tSpan) * plotW;
  const yToPx = (y) => padTop + (1 - (y - yMin) / Math.max(1, yMax - yMin)) * plotH;

  // Build step path — each bonus change is a horizontal→vertical→horizontal step.
  // Extend the last value horizontally to today (so "current bonus" is visible).
  let path = '';
  points.forEach((p, i) => {
    const x = xToPx(p.t);
    const y = yToPx(p.bonus);
    if (i === 0) path += `M${x},${y}`;
    else {
      const prevY = yToPx(points[i - 1].bonus);
      path += ` L${x},${prevY} L${x},${y}`;
    }
  });
  // Extend to the right edge so the line continues to "now"
  {
    const xEnd = xToPx(tMax);
    const yEnd = yToPx(points[points.length - 1].bonus);
    path += ` L${xEnd},${yEnd}`;
  }

  // Fill path — step area under the line
  const fillPath = path + ` L${xToPx(tMax)},${yToPx(yMin)} L${xToPx(tMin)},${yToPx(yMin)} Z`;

  // Color by verdict
  const verdictColor = isAtHigh
    ? '#059669'
    : (curr >= high * 0.9 ? '#D97706' : (curr > avg ? '#2563eb' : '#DC2626'));
  const verdictText = isAtHigh
    ? '★ AT ALL-TIME HIGH'
    : (curr >= high * 0.9 ? 'NEAR HIGH' : (curr > avg ? 'ABOVE AVG' : 'BELOW AVG — WAIT'));

  // Label formatting depends on whether the value represents points or USD:
  //   points → "100K" / "60K"
  //   USD   → "$1,925" / "$385" (for night bonuses and cash bonuses)
  // Y-axis ticks use the CURRENT observation's unit so the summary bars
  // match the current-value label. Per-point labels can mix units.
  const formatBonusRaw = (v, isUsd) => {
    if (isUsd) {
      if (v >= 1000) return `$${(v / 1000).toFixed(v % 1000 === 0 ? 0 : 1)}k`;
      return `$${Math.round(v).toLocaleString()}`;
    }
    return v >= 1000 ? `${(v / 1000).toFixed(v % 1000 === 0 ? 0 : 1)}k` : `${Math.round(v)}`;
  };
  const formatBonus = (v) => formatBonusRaw(v, currIsUsd);

  // Ticks on Y axis: min, avg, max
  const yTicks = [yMin, avg, high];

  return (
    <div style={{ background: T.shimmerSub, borderRadius: 10, padding: 8 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
        <div style={{
          fontSize: 10, fontWeight: 700, color: '#fff', background: verdictColor,
          padding: '2px 8px', borderRadius: 4, fontFamily: "'JetBrains Mono', monospace",
        }}>{verdictText}</div>
        <div style={{ fontSize: 10, color: T.textTer, fontFamily: "'JetBrains Mono', monospace" }}>
          {trend.data_points.length} obs since {trend.data_points[0].date}
        </div>
      </div>

      <svg width="100%" viewBox={`0 0 ${W} ${H}`} style={{ display: 'block' }}>
        {/* Y gridlines */}
        {yTicks.map((y, i) => (
          <g key={i}>
            <line
              x1={padLeft} y1={yToPx(y)} x2={W - padRight} y2={yToPx(y)}
              stroke={T.cardBorder}
              strokeDasharray={i === 2 ? '3,3' : (i === 1 ? '1,3' : '')}
              strokeWidth="1"
            />
            <text
              x={padLeft - 4} y={yToPx(y) + 3}
              textAnchor="end" fontSize="9"
              fill={T.textTer} fontFamily="'JetBrains Mono', monospace"
            >{formatBonus(Math.round(y))}</text>
          </g>
        ))}

        {/* Area fill */}
        <path d={fillPath} fill={verdictColor} opacity="0.12"/>
        {/* Step line */}
        <path d={path} fill="none" stroke={verdictColor} strokeWidth="2"/>
        {/* Small dot at each actual observation so users can see change events */}
        {points.map((p, i) => (
          <circle key={i} cx={xToPx(p.t)} cy={yToPx(p.bonus)} r="2.5" fill={verdictColor} opacity="0.7"/>
        ))}
        {/* Current-value dot at the right edge (today) */}
        <circle cx={xToPx(tMax)} cy={yToPx(curr)} r="4" fill={verdictColor}/>
        <circle cx={xToPx(tMax)} cy={yToPx(curr)} r="6" fill={verdictColor} opacity="0.3"/>

        {/* X labels — year ticks spanning the actual time range */}
        {(() => {
          const startY = new Date(tMin).getUTCFullYear();
          const endY = new Date(tMax).getUTCFullYear();
          const years = [];
          for (let y = startY; y <= endY; y++) years.push(y);
          // If too many years, show every other
          const step = years.length > 8 ? 2 : 1;
          return years.filter((_, i) => i % step === 0).map((y) => {
            const t = Date.UTC(y, 0, 1);
            const x = xToPx(t);
            return (
              <g key={y}>
                <line x1={x} y1={H - padBottom} x2={x} y2={H - padBottom + 3} stroke={T.textTer} opacity="0.4"/>
                <text x={x} y={H - 4} textAnchor="middle" fontSize="9" fill={T.textTer} fontFamily="'JetBrains Mono', monospace">{y}</text>
              </g>
            );
          });
        })()}

        {/* Current value label */}
        <text
          x={xToPx(tMax) - 4} y={yToPx(curr) - 8}
          textAnchor="end" fontSize="10" fontWeight="700"
          fill={verdictColor} fontFamily="'JetBrains Mono', monospace"
        >{formatBonus(curr)}</text>
      </svg>

      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10, color: T.textTer, fontFamily: "'JetBrains Mono', monospace", marginTop: 4, paddingLeft: padLeft, paddingRight: padRight }}>
        <div>Low: {formatBonus(low)}</div>
        <div>Avg: {formatBonus(Math.round(avg))}</div>
        <div>High: {formatBonus(high)}</div>
      </div>
    </div>
  );
}
