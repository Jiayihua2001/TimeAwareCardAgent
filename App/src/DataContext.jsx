/**
 * DataContext.jsx — Hoisted data layer so tab switches never re-fetch.
 *
 * Before: each screen (Home, Next Card, Cards, ...) mounted its own
 *   useRecommendations / useTopCards / useSimulation hooks. Every tab
 *   switch unmounted + remounted those hooks, triggering fresh network
 *   calls (~15s LLM, ~3s simulator).
 *
 * After: the hooks live in WebAppInner, which stays mounted for the
 *   lifetime of the app shell. Screens consume the cached React state
 *   via useData(). Fetches fire ONLY when user profile / query / model
 *   change — never on tab change.
 */

import { createContext, useContext, useState } from 'react';
import { useRecommendations, useTopCards, useSimulation } from './useRecommendations.js';
import { useUser } from './UserContext.jsx';

export const DataCtx = createContext(null);
export const useData = () => useContext(DataCtx);

export function DataProvider({ children, topK = 20, simEnabled = true, initialHorizonMonths = 6 }) {
  const { user, query, model } = useUser();
  // Horizon + forced-first-card live here so changes re-run /simulate
  // and Children just read the result. Both are cached in useSimulation
  // so toggling back to a previously-computed combination is instant.
  const [simHorizonMonths, setSimHorizonMonths] = useState(initialHorizonMonths);
  const [forceFirstCardId, setForceFirstCardId] = useState(null);

  const rec = useRecommendations(user, query, { model });
  const top = useTopCards(user, topK);
  const sim = useSimulation(user, {
    horizonMonths: simHorizonMonths,
    forceFirstCardId,
    enabled: simEnabled,
  });

  return (
    <DataCtx.Provider value={{
      rec, top, sim,
      simHorizonMonths, setSimHorizonMonths,
      forceFirstCardId, setForceFirstCardId,
    }}>
      {children}
    </DataCtx.Provider>
  );
}
