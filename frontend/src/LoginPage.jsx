import React, { useState } from 'react';
import { useMsal } from '@azure/msal-react';
import { InteractionStatus } from '@azure/msal-browser';
import { loginRequest } from './authConfig.js';
// import { SLTMobitelLogo } from './App.jsx';

function MicrosoftIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 23 23" aria-hidden="true">
      <rect x="1" y="1" width="10" height="10" fill="#f25022" />
      <rect x="12" y="1" width="10" height="10" fill="#7fba00" />
      <rect x="1" y="12" width="10" height="10" fill="#00a4ef" />
      <rect x="12" y="12" width="10" height="10" fill="#ffb900" />
    </svg>
  );
}

export default function LoginPage() {
  const { instance, inProgress } = useMsal();
  const [error, setError] = useState('');
  const busy = inProgress !== InteractionStatus.None;

  const handleLogin = async () => {
    setError('');
    try {
      await instance.loginRedirect(loginRequest);
    } catch (e) {
      setError(e.message || 'Sign-in failed. Please try again.');
    }
  };

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 9999,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'rgba(0, 0, 0, 0.55)',
        padding: '16px',
      }}
    >
      <div
        style={{
          background: '#ffffff',
          borderRadius: '28px',
          padding: '48px 50px',
          width: '100%',
          maxWidth: '600px',
          textAlign: 'center',
          boxShadow: '0 25px 60px rgba(0, 0, 0, 0.35)',
        }}
      >
        {/* <div style={{ display: 'flex', justifyContent: 'center', marginBottom: '22px' }}>
          <SLTMobitelLogo />
        </div> */}

        <div style={{ fontSize: '1.9rem', fontWeight: 600, color: '#2c3e50' }}>
          Welcome to
        </div>
        <div
          style={{
            fontSize: '2.4rem',
            fontWeight: 800,
            color: '#004C97',
            margin: '6px 0 18px',
          }}
        >
          Lead Qualification
        </div>
        <p style={{ color: '#64748b', fontSize: '1.05rem', margin: '0 0 34px' }}>
          Please authenticate to continue
        </p>

        <button
          type="button"
          onClick={handleLogin}
          disabled={busy}
          style={{
            width: '100%',
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '12px',
            padding: '16px',
            borderRadius: '12px',
            border: '2px solid #004C97',
            background: '#ffffff',
            color: '#1e293b',
            fontSize: '1.1rem',
            fontWeight: 600,
            cursor: busy ? 'not-allowed' : 'pointer',
            opacity: busy ? 0.6 : 1,
          }}
        >
          <MicrosoftIcon />
          {busy ? 'Signing in…' : 'Sign in with Microsoft'}
        </button>

        {error && (
          <p style={{ color: '#dc2626', fontSize: '0.9rem', marginTop: '16px' }}>{error}</p>
        )}
      </div>
    </div>
  );
}