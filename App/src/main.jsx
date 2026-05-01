import React, { useState, useEffect } from 'react';
import ReactDOM from 'react-dom/client';
import App from './App.jsx';
import WebApp from './WebApp.jsx';
import { UserProvider } from './UserContext.jsx';
import { OnboardingGate } from './Onboarding.jsx';

const LAYOUT_KEY = 'card-agent-layout';
const DESKTOP_BREAKPOINT = 960;

function Root() {
  const pickAuto = () => (window.innerWidth >= DESKTOP_BREAKPOINT ? 'web' : 'mobile');
  const [layout, setLayout] = useState(() => {
    try {
      const saved = localStorage.getItem(LAYOUT_KEY);
      if (saved === 'web' || saved === 'mobile') return saved;
    } catch (_) {}
    return pickAuto();
  });
  const [autoMode, setAutoMode] = useState(() => {
    try { return localStorage.getItem(LAYOUT_KEY) == null; } catch (_) { return true; }
  });
  // Track theme preference so onboarding can match the main app's look
  const [isDark, setIsDark] = useState(false);

  useEffect(() => {
    if (!autoMode) return;
    const onResize = () => setLayout(pickAuto());
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [autoMode]);

  const toggleLayout = () => {
    const next = layout === 'web' ? 'mobile' : 'web';
    setLayout(next);
    setAutoMode(false);
    try { localStorage.setItem(LAYOUT_KEY, next); } catch (_) {}
  };

  return (
    <UserProvider>
      <OnboardingGate isDark={isDark}>
        {layout === 'web' ? <WebApp /> : <App />}

        <div
          onClick={toggleLayout}
          style={{
            position: 'fixed', bottom: 16, right: 16, zIndex: 9999,
            padding: '8px 12px', borderRadius: 20,
            background: 'rgba(28,28,40,0.85)', color: '#fff',
            backdropFilter: 'blur(8px)', WebkitBackdropFilter: 'blur(8px)',
            fontSize: 11, fontFamily: "'JetBrains Mono', ui-monospace, monospace",
            fontWeight: 600, letterSpacing: '0.06em', textTransform: 'uppercase',
            cursor: 'pointer', boxShadow: '0 4px 20px rgba(0,0,0,0.2)',
            border: '1px solid rgba(255,255,255,0.1)', userSelect: 'none',
          }}
          title={autoMode ? 'Auto-detected' : 'Manual override'}>
          {layout === 'web' ? '🖥 Web' : '📱 Mobile'}
        </div>
      </OnboardingGate>
    </UserProvider>
  );
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <Root />
  </React.StrictMode>
);
