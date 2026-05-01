/**
 * UserContext.jsx — Shared user profile state for both mobile and desktop shells
 */

import { createContext, useContext, useState, useEffect } from 'react';
import { DEFAULT_USER } from './useRecommendations.js';

export const UserCtx = createContext({
  user: DEFAULT_USER,
  query: 'What is the best credit card to apply for right now?',
  model: null,
  setUser: () => {},
  setQuery: () => {},
  setModel: () => {},
});

export const useUser = () => useContext(UserCtx);

export function UserProvider({ children }) {
  const [user, setUser] = useState(() => {
    try {
      const raw = localStorage.getItem('card-agent-user-profile');
      if (raw) return JSON.parse(raw);
    } catch (_) {}
    return DEFAULT_USER;
  });
  const [query, setQuery] = useState('What is the best credit card to apply for right now?');
  const [model, setModel] = useState(() => {
    try { return localStorage.getItem('card-agent-model') || null; } catch (_) { return null; }
  });

  useEffect(() => {
    try {
      localStorage.setItem('card-agent-user-profile', JSON.stringify(user));
    } catch (_) {}
  }, [user]);

  useEffect(() => {
    try {
      if (model) localStorage.setItem('card-agent-model', model);
      else localStorage.removeItem('card-agent-model');
    } catch (_) {}
  }, [model]);

  return (
    <UserCtx.Provider value={{ user, query, model, setUser, setQuery, setModel }}>
      {children}
    </UserCtx.Provider>
  );
}
