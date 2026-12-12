import React, { useState, useEffect } from 'react';
import api from '../../api';

const MailIcon = () => (
  <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <rect x="2" y="4" width="20" height="16" rx="3" />
    <path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7" />
  </svg>
);

const LockIcon = () => (
  <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
    <path d="M7 11V7a5 5 0 0 1 10 0v4" />
  </svg>
);

const UserIcon = () => (
  <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" />
    <circle cx="12" cy="7" r="4" />
  </svg>
);

const EyeIcon = ({ open }) =>
  open ? (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94" />
      <path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19" />
      <line x1="1" y1="1" x2="23" y2="23" />
    </svg>
  ) : (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  );

const GmailIcon = () => (
  <svg width="20" height="20" viewBox="0 0 48 48" aria-hidden="true">
    <path fill="#4CAF50" d="M45 16.2l-5 2.75-5 4.75L35 40h7c1.657 0 3-1.343 3-3V16.2z" />
    <path fill="#1E88E5" d="M3 16.2l3.614 1.71L13 23.7V40H6c-1.657 0-3-1.343-3-3V16.2z" />
    <polygon fill="#E53935" points="35,11.2 24,19.45 13,11.2 12,17 13,23.7 24,31.95 35,23.7 36,17" />
    <path fill="#C62828" d="M3 12.298V16.2l10 7.5V11.2L9.876 8.859C9.132 8.301 8.228 8 7.298 8h0C4.924 8 3 9.924 3 12.298z" />
    <path fill="#FBC02D" d="M45 12.298V16.2l-10 7.5V11.2l3.124-2.341C38.868 8.301 39.772 8 40.702 8h0C43.076 8 45 9.924 45 12.298z" />
  </svg>
);

const Login = ({ onLoginSuccess, showNotification }) => {
  const [mode, setMode] = useState('signin'); // 'signin' | 'signup'
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const [googleClientId, setGoogleClientId] = useState(import.meta.env.VITE_GOOGLE_CLIENT_ID || '');

  useEffect(() => {
    let active = true;
    api
      .get('/api/auth/config')
      .then((res) => {
        if (active && res.data?.google_client_id) {
          setGoogleClientId(res.data.google_client_id);
        }
      })
      .catch(() => {
        // Fallback to VITE_GOOGLE_CLIENT_ID if /api/auth/config is unreachable
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSubmit = async (e) => {
    e.preventDefault();
    const trimmedEmail = email.trim();
    if (!trimmedEmail || !password) return;

    setLoading(true);
    try {
      if (mode === 'signup') {
        if (password.length < 8) {
          showNotification('error', 'Password must be at least 8 characters.');
          setLoading(false);
          return;
        }
        await api.post('/api/auth/register', {
          username: name.trim() || undefined,
          email: trimmedEmail,
          password,
        });
      }

      const response = await api.post('/api/auth/login', {
        identifier: trimmedEmail,
        password,
      });

      const userToken = response.data.access_token;
      onLoginSuccess(userToken);
      showNotification(
        'success',
        mode === 'signup' ? 'Account created and signed in.' : 'Signed in successfully.'
      );
    } catch (error) {
      const errorDetail =
        error.response?.data?.detail ||
        (mode === 'signup'
          ? 'Could not create account. Please try again.'
          : 'Invalid email or password.');
      showNotification('error', errorDetail);
    } finally {
      setLoading(false);
    }
  };

  const handleGmailLogin = () => {
    if (!googleClientId) {
      showNotification(
        'error',
        'Gmail login is not configured yet. Set GOOGLE_CLIENT_ID to enable Google OAuth.'
      );
      return;
    }

    const oauth2 = window.google?.accounts?.oauth2;
    if (!oauth2) {
      showNotification('error', 'Google Sign-In script is still loading. Please try again.');
      return;
    }

    setGoogleLoading(true);
    try {
      const tokenClient = oauth2.initTokenClient({
        client_id: googleClientId,
        scope: 'openid email profile',
        callback: async (tokenResponse) => {
          if (tokenResponse?.error || !tokenResponse?.access_token) {
            setGoogleLoading(false);
            showNotification('error', tokenResponse?.error_description || 'Google sign-in was cancelled.');
            return;
          }
          try {
            const res = await api.post('/api/auth/google', {
              access_token: tokenResponse.access_token,
            });
            onLoginSuccess(res.data.access_token);
            showNotification('success', 'Signed in with Gmail.');
          } catch (err) {
            const detail = err.response?.data?.detail || 'Gmail sign-in failed.';
            showNotification('error', detail);
          } finally {
            setGoogleLoading(false);
          }
        },
        error_callback: () => {
          setGoogleLoading(false);
          showNotification('error', 'Unable to open Gmail sign-in popup.');
        },
      });
      tokenClient.requestAccessToken({ prompt: 'select_account' });
    } catch (err) {
      setGoogleLoading(false);
      showNotification('error', 'Failed to initialize Gmail sign-in.');
    }
  };

  const isBusy = loading || googleLoading;

  return (
    <div className="auth-form">
      <div className="auth-mode-tabs" role="tablist" aria-label="Authentication mode">
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'signin'}
          className={`auth-mode-tab ${mode === 'signin' ? 'active' : ''}`}
          onClick={() => setMode('signin')}
          disabled={isBusy}
        >
          Sign In
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'signup'}
          className={`auth-mode-tab ${mode === 'signup' ? 'active' : ''}`}
          onClick={() => setMode('signup')}
          disabled={isBusy}
        >
          Sign Up
        </button>
      </div>

      <form onSubmit={handleSubmit}>
        {mode === 'signup' && (
          <div className="form-group">
            <label htmlFor="auth-name">Full Name</label>
            <div className="auth-input-wrap">
              <span className="auth-input-icon"><UserIcon /></span>
              <input
                id="auth-name"
                type="text"
                placeholder="Enter your name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                disabled={isBusy}
                autoComplete="name"
              />
            </div>
          </div>
        )}

        <div className="form-group">
          <label htmlFor="auth-email">Email ID</label>
          <div className="auth-input-wrap">
            <span className="auth-input-icon"><MailIcon /></span>
            <input
              id="auth-email"
              type="email"
              required
              placeholder="name@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={isBusy}
              autoComplete="email"
            />
          </div>
        </div>

        <div className="form-group">
          <label htmlFor="auth-password">Password</label>
          <div className="auth-input-wrap">
            <span className="auth-input-icon"><LockIcon /></span>
            <input
              id="auth-password"
              type={showPassword ? 'text' : 'password'}
              required
              minLength={mode === 'signup' ? 8 : undefined}
              placeholder={mode === 'signup' ? 'Minimum 8 characters' : 'Enter your password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={isBusy}
              autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
            />
            <button
              type="button"
              className="auth-input-toggle"
              onClick={() => setShowPassword((prev) => !prev)}
              aria-label={showPassword ? 'Hide password' : 'Show password'}
              tabIndex={-1}
            >
              <EyeIcon open={showPassword} />
            </button>
          </div>
        </div>

        <button type="submit" className="btn-auth-submit" disabled={isBusy}>
          {loading
            ? mode === 'signup'
              ? 'Creating Account...'
              : 'Signing In...'
            : mode === 'signup'
            ? 'Create Account'
            : 'Sign In'}
        </button>
      </form>

      <div className="auth-divider">
        <span>or continue with</span>
      </div>

      <button
        type="button"
        className="btn-gmail-auth"
        onClick={handleGmailLogin}
        disabled={isBusy}
      >
        <GmailIcon />
        <span>{googleLoading ? 'Connecting to Gmail...' : 'Continue with Gmail'}</span>
      </button>
    </div>
  );
};

export default Login;
