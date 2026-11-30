import React from 'react';
import { createRoot } from 'react-dom/client';
import { PublicClientApplication, InteractionStatus } from '@azure/msal-browser';
import { MsalProvider, useIsAuthenticated, useMsal } from '@azure/msal-react';
import App from './App.jsx';
import LoginPage from './LoginPage.jsx';
import { msalConfig } from './authConfig.js';
import './style.css';

function AuthGate() {
  const isAuthenticated = useIsAuthenticated();
  const { inProgress } = useMsal();

  // MSAL is still starting up or reading the sign-in result from the URL
  const checkingSession =
    inProgress === InteractionStatus.Startup ||
    inProgress === InteractionStatus.HandleRedirect;

  const showLogin = !isAuthenticated && !checkingSession;

  return (
    <>
      <div
        aria-hidden={!isAuthenticated}
        style={
          isAuthenticated
            ? undefined
            : { filter: 'blur(6px)', pointerEvents: 'none', userSelect: 'none' }
        }
      >
        <App />
      </div>
      {showLogin && <LoginPage />}
    </>
  );
}

const msalInstance = new PublicClientApplication(msalConfig);

msalInstance.initialize().then(() => {
  createRoot(document.getElementById('root')).render(
    <MsalProvider instance={msalInstance}>
      <AuthGate />
    </MsalProvider>
  );
});