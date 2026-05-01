/**
 * ModelPicker.jsx — dropdown to pick the LLM model used by /recommend.
 *
 * Reads options from GET /models (populated server-side based on which
 * API keys are set). Selection persists via UserContext → localStorage.
 */

import { useEffect, useState } from 'react';
import { getModels } from './api';
import { useUser } from './UserContext.jsx';

export function ModelPicker({ compact = false, T = null }) {
  const { model, setModel } = useUser();
  const [info, setInfo] = useState(null);
  const [err, setErr] = useState(null);

  useEffect(() => {
    getModels()
      .then(setInfo)
      .catch((e) => setErr(e.message || String(e)));
  }, []);

  if (err) return null;
  if (!info) return null;

  const current = model || info.default;
  const base = {
    background: T?.shimmerSub || '#f4f4f5',
    color: T?.textSec || '#52525b',
    border: `1px solid ${T?.border || '#e4e4e7'}`,
    borderRadius: 8,
    padding: compact ? '4px 8px' : '6px 10px',
    fontSize: compact ? 11 : 12,
    fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
    outline: 'none',
    cursor: 'pointer',
  };

  return (
    <select
      value={current}
      onChange={(e) => setModel(e.target.value)}
      style={base}
      title="LLM model used for recommendations"
    >
      {info.models.map((m) => (
        <option key={m.id} value={m.id} disabled={!m.available}>
          {m.label}{m.available ? '' : ' (no key)'}
        </option>
      ))}
    </select>
  );
}

export default ModelPicker;
