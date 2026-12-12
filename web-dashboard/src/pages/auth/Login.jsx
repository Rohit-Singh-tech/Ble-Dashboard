import React, { useState, useEffect, useRef } from 'react';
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

const ShieldMailIcon = () => (
  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
    <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
    <path d="m9 12 2 2 4-4" />
  </svg>
);

const ArrowLeftIcon = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round">
    <path d="m12 19-7-7 7-7" />
    <path d="M19 12H5" />
  </svg>
);

const OtpDigitInput = ({ value, onChange, disabled }) => {
  const inputRefs = useRef([]);
  const digits = Array.from({ length: 6 }, (_, idx) => value[idx] || '');

  useEffect(() => {
    inputRefs.current[0]?.focus();
  }, []);

  const updateAt = (index, char) => {
    const clean = char.replace(/\D/g, '');
    if (!clean) {
      const next = digits.map((d, i) => (i === index ? '' : d)).join('');
      onChange(next);
      return;
    }

    if (clean.length > 1) {
      const pasted = clean.slice(0, 6);
      onChange(pasted);
      const focusIdx = Math.min(pasted.length - 1, 5);
      inputRefs.current[focusIdx]?.focus();
      return;
    }

    const nextDigits = [...digits];
    nextDigits[index] = clean;
    onChange(nextDigits.join(''));
    if (index < 5) {
      inputRefs.current[index + 1]?.focus();
    }
  };

  const handleKeyDown = (index, e) => {
    if (e.key === 'Backspace') {
      if (digits[index]) {
        e.preventDefault();
        updateAt(index, '');
      } else if (index > 0) {
        e.preventDefault();
        const prevIdx = index - 1;
        const nextDigits = [...digits];
        nextDigits[prevIdx] = '';
        onChange(nextDigits.join(''));
        inputRefs.current[prevIdx]?.focus();
      }
    } else if (e.key === 'ArrowLeft' && index > 0) {
      e.preventDefault();
      inputRefs.current[index - 1]?.focus();
    } else if (e.key === 'ArrowRight' && index < 5) {
      e.preventDefault();
      inputRefs.current[index + 1]?.focus();
    }
  };

  const handlePaste = (e) => {
    e.preventDefault();
    const pasted = (e.clipboardData?.getData('text') || '').replace(/\D/g, '').slice(0, 6);
    if (!pasted) return;
    onChange(pasted);
    const focusIdx = Math.min(pasted.length - 1, 5);
    inputRefs.current[focusIdx]?.focus();
  };

  return (
    <div className="auth-otp-boxes" role="group" aria-label="6-digit verification code">
      {digits.map((digit, idx) => (
        <input
          key={idx}
          ref={(el) => {
            inputRefs.current[idx] = el;
          }}
          className={`auth-otp-digit ${digit ? 'filled' : ''}`}
          type="text"
          inputMode="numeric"
          autoComplete={idx === 0 ? 'one-time-code' : 'off'}
          maxLength={6}
          aria-label={`OTP digit ${idx + 1}`}
          value={digit}
          onChange={(e) => updateAt(idx, e.target.value)}
          onKeyDown={(e) => handleKeyDown(idx, e)}
          onPaste={handlePaste}
          disabled={disabled}
        />
      ))}
    </div>
  );
};

const OtpVerificationPanel = ({
  title,
  subtitle,
  email,
  otp,
  onOtpChange,
  onSubmit,
  onResend,
  onEdit,
  editLabel,
  onBack,
  backLabel,
  submitLabel,
  submittingLabel,
  loading,
  resendCooldown,
}) => (
  <div className="auth-form auth-otp-panel">
    <button
      type="button"
      className="auth-card-back-btn"
      onClick={onBack}
      disabled={loading}
      aria-label={backLabel}
      title={backLabel}
    >
      <ArrowLeftIcon />
    </button>

    <div className="auth-otp-hero">
      <div className="auth-otp-badge" aria-hidden="true">
        <ShieldMailIcon />
      </div>
      <h3>{title}</h3>
      <p className="auth-otp-subtitle">{subtitle}</p>
      <div className="auth-otp-email-chip">
        <MailIcon />
        <span>{email}</span>
      </div>
    </div>

    <form onSubmit={onSubmit} autoComplete="off">
      <OtpDigitInput value={otp} onChange={onOtpChange} disabled={loading} />
      <p className="auth-otp-expiry">Code expires in 10 minutes</p>

      <button type="submit" className="btn-auth-submit" disabled={loading || otp.length !== 6}>
        {loading ? submittingLabel : submitLabel}
      </button>
    </form>

    <div className="auth-otp-footer">
      {resendCooldown > 0 ? (
        <span className="auth-otp-cooldown">Resend OTP in {resendCooldown}s</span>
      ) : (
        <button
          type="button"
          className="auth-forgot-link"
          onClick={onResend}
          disabled={loading}
        >
          Resend OTP
        </button>
      )}

      <button
        type="button"
        className="auth-forgot-link"
        onClick={onEdit}
        disabled={loading}
      >
        {editLabel}
      </button>
    </div>
  </div>
);

const GoogleIcon = () => (
  <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
    <path
      fill="#4285F4"
      d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"
    />
    <path
      fill="#34A853"
      d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"
    />
    <path
      fill="#FBBC05"
      d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"
    />
    <path
      fill="#EA4335"
      d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"
    />
  </svg>
);

const Login = ({ onLoginSuccess, showNotification }) => {
  const [mode, setMode] = useState('signin'); // 'signin' | 'signup' | 'forgot'
  const [signupStep, setSignupStep] = useState('form'); // 'form' | 'otp'
  const [forgotStep, setForgotStep] = useState('email'); // 'email' | 'otp' | 'reset'
  const [inputsUnlocked, setInputsUnlocked] = useState(false);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [otp, setOtp] = useState('');
  const [resetToken, setResetToken] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [showNewPassword, setShowNewPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);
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

  useEffect(() => {
    if (resendCooldown <= 0) return undefined;
    const timer = setInterval(() => {
      setResendCooldown((prev) => (prev > 1 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(timer);
  }, [resendCooldown]);

  const switchMode = (nextMode) => {
    setMode(nextMode);
    setSignupStep('form');
    setForgotStep('email');
    setInputsUnlocked(false);
    setName('');
    setEmail('');
    setPassword('');
    setOtp('');
    setResetToken('');
    setShowPassword(false);
  };

  const openForgotPassword = () => {
    setMode('forgot');
    setForgotStep('email');
    setOtp('');
    setResetToken('');
    setNewPassword('');
    setConfirmPassword('');
  };

  const backToSignIn = () => {
    setMode('signin');
    setSignupStep('form');
    setForgotStep('email');
    setInputsUnlocked(false);
    setPassword('');
    setOtp('');
    setResetToken('');
    setNewPassword('');
    setConfirmPassword('');
    setShowPassword(false);
  };

  const handleSendSignupOtp = async (e) => {
    if (e) e.preventDefault();
    const trimmedEmail = email.trim();
    if (!trimmedEmail || !password) return;
    if (password.length < 8) {
      showNotification('error', 'Password must be at least 8 characters.');
      return;
    }

    setLoading(true);
    try {
      const res = await api.post('/api/auth/register/send-otp', {
        username: name.trim() || undefined,
        email: trimmedEmail,
        password,
      });
      setSignupStep('otp');
      setOtp('');
      setResendCooldown(30);
      showNotification(
        'success',
        res.data?.message || `Verification OTP sent to ${trimmedEmail}.`
      );
    } catch (error) {
      showNotification(
        'error',
        error.response?.data?.detail || 'Could not send verification OTP. Please try again.'
      );
    } finally {
      setLoading(false);
    }
  };

  const handleVerifySignupOtp = async (e) => {
    e.preventDefault();
    const trimmedEmail = email.trim();
    const cleanedOtp = otp.trim();
    if (!trimmedEmail || cleanedOtp.length !== 6) {
      showNotification('error', 'Please enter the 6-digit OTP sent to your email.');
      return;
    }

    setLoading(true);
    try {
      const res = await api.post('/api/auth/register/verify-otp', {
        email: trimmedEmail,
        otp: cleanedOtp,
      });
      onLoginSuccess(res.data.access_token);
      showNotification('success', 'Email verified! Account created and signed in.');
    } catch (error) {
      showNotification(
        'error',
        error.response?.data?.detail || 'Invalid or expired OTP.'
      );
    } finally {
      setLoading(false);
    }
  };

  const handleSendOtp = async (e) => {
    if (e) e.preventDefault();
    const trimmedEmail = email.trim();
    if (!trimmedEmail) return;

    setLoading(true);
    try {
      const res = await api.post('/api/auth/forgot-password', { email: trimmedEmail });
      setForgotStep('otp');
      setOtp('');
      setResendCooldown(30);
      showNotification(
        'success',
        res.data?.message || 'If an account exists for that email, a 6-digit OTP has been sent.'
      );
    } catch (error) {
      showNotification('error', error.response?.data?.detail || 'Failed to send verification OTP.');
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyOtp = async (e) => {
    e.preventDefault();
    const trimmedEmail = email.trim();
    const cleanedOtp = otp.trim();
    if (!trimmedEmail || cleanedOtp.length !== 6) {
      showNotification('error', 'Please enter the 6-digit OTP sent to your email.');
      return;
    }

    setLoading(true);
    try {
      const res = await api.post('/api/auth/verify-reset-otp', {
        email: trimmedEmail,
        otp: cleanedOtp,
      });
      setResetToken(res.data.reset_token);
      setOtp('');
      setForgotStep('reset');
      showNotification('success', 'OTP verified. Create your new password.');
    } catch (error) {
      showNotification('error', error.response?.data?.detail || 'Invalid or expired OTP.');
    } finally {
      setLoading(false);
    }
  };

  const handleResetPassword = async (e) => {
    e.preventDefault();
    if (newPassword.length < 8) {
      showNotification('error', 'New password must be at least 8 characters.');
      return;
    }
    if (newPassword !== confirmPassword) {
      showNotification('error', 'Passwords do not match.');
      return;
    }

    setLoading(true);
    try {
      await api.post('/api/auth/reset-password', {
        token: resetToken,
        new_password: newPassword,
      });
      setPassword('');
      backToSignIn();
      showNotification('success', 'Password reset successfully. Sign in with your new password.');
    } catch (error) {
      showNotification('error', error.response?.data?.detail || 'Could not reset password.');
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (mode === 'signup') {
      await handleSendSignupOtp(e);
      return;
    }

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !password) return;

    setLoading(true);
    try {
      const response = await api.post('/api/auth/login', {
        identifier: trimmedEmail,
        password,
      });

      const userToken = response.data.access_token;
      onLoginSuccess(userToken);
      showNotification('success', 'Signed in successfully.');
    } catch (error) {
      const errorDetail = error.response?.data?.detail || 'Invalid email or password.';
      showNotification('error', errorDetail);
    } finally {
      setLoading(false);
    }
  };

  const handleGoogleLogin = () => {
    if (!googleClientId) {
      showNotification(
        'error',
        'Google login is not configured yet. Set GOOGLE_CLIENT_ID to enable Google OAuth.'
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
            showNotification('success', 'Signed in with Google.');
          } catch (err) {
            const detail = err.response?.data?.detail || 'Google sign-in failed.';
            showNotification('error', detail);
          } finally {
            setGoogleLoading(false);
          }
        },
        error_callback: () => {
          setGoogleLoading(false);
          showNotification('error', 'Unable to open Google sign-in popup.');
        },
      });
      tokenClient.requestAccessToken({ prompt: 'select_account' });
    } catch (err) {
      setGoogleLoading(false);
      showNotification('error', 'Failed to initialize Google sign-in.');
    }
  };

  const isBusy = loading || googleLoading;

  if (mode === 'forgot') {
    if (forgotStep === 'otp') {
      return (
        <OtpVerificationPanel
          title="Verify Verification Code"
          subtitle="Enter the 6-digit OTP sent to"
          email={email.trim()}
          otp={otp}
          onOtpChange={setOtp}
          onSubmit={handleVerifyOtp}
          onResend={() => handleSendOtp()}
          onEdit={() => setForgotStep('email')}
          editLabel="Change email"
          onBack={backToSignIn}
          backLabel="Back to Sign In"
          submitLabel="Verify OTP"
          submittingLabel="Verifying OTP..."
          loading={loading}
          resendCooldown={resendCooldown}
        />
      );
    }

    return (
      <div className="auth-form">
        <button
          type="button"
          className="auth-card-back-btn"
          onClick={backToSignIn}
          disabled={loading}
          aria-label="Back to Sign In"
          title="Back to Sign In"
        >
          <ArrowLeftIcon />
        </button>

        <div className="auth-panel-header">
          <h3>{forgotStep === 'email' ? 'Recover Password' : 'Create New Password'}</h3>
          <p>
            {forgotStep === 'email'
              ? 'Enter your registered email ID to receive a 6-digit verification code.'
              : 'Set a strong new password (at least 8 characters) for your account.'}
          </p>
        </div>

        {forgotStep === 'email' && (
          <form onSubmit={handleSendOtp} autoComplete="off">
            <div className="form-group">
              <label htmlFor="forgot-email">Registered Email ID</label>
              <div className="auth-input-wrap">
                <span className="auth-input-icon"><MailIcon /></span>
                <input
                  id="forgot-email"
                  type="email"
                  required
                  placeholder="name@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  disabled={loading}
                  autoComplete="email"
                />
              </div>
            </div>
            <button type="submit" className="btn-auth-submit" disabled={loading}>
              {loading ? 'Sending OTP...' : 'Send Verification OTP'}
            </button>
          </form>
        )}

        {forgotStep === 'reset' && (
          <form onSubmit={handleResetPassword} autoComplete="off">
            <div className="form-group">
              <label htmlFor="forgot-new-password">New Password</label>
              <div className="auth-input-wrap">
                <span className="auth-input-icon"><LockIcon /></span>
                <input
                  id="forgot-new-password"
                  type={showNewPassword ? 'text' : 'password'}
                  required
                  minLength={8}
                  placeholder="Minimum 8 characters"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  disabled={loading}
                  autoComplete="new-password"
                />
                <button
                  type="button"
                  className="auth-input-toggle"
                  onClick={() => setShowNewPassword((prev) => !prev)}
                  aria-label={showNewPassword ? 'Hide password' : 'Show password'}
                  tabIndex={-1}
                >
                  <EyeIcon open={showNewPassword} />
                </button>
              </div>
            </div>

            <div className="form-group">
              <label htmlFor="forgot-confirm-password">Confirm New Password</label>
              <div className="auth-input-wrap">
                <span className="auth-input-icon"><LockIcon /></span>
                <input
                  id="forgot-confirm-password"
                  type={showConfirmPassword ? 'text' : 'password'}
                  required
                  minLength={8}
                  placeholder="Re-enter new password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  disabled={loading}
                  autoComplete="new-password"
                />
                <button
                  type="button"
                  className="auth-input-toggle"
                  onClick={() => setShowConfirmPassword((prev) => !prev)}
                  aria-label={showConfirmPassword ? 'Hide password' : 'Show password'}
                  tabIndex={-1}
                >
                  <EyeIcon open={showConfirmPassword} />
                </button>
              </div>
            </div>

            <button type="submit" className="btn-auth-submit" disabled={loading}>
              {loading ? 'Updating Password...' : 'Save New Password'}
            </button>
          </form>
        )}
      </div>
    );
  }

  if (mode === 'signup' && signupStep === 'otp') {
    return (
      <OtpVerificationPanel
        title="Verify Your Email"
        subtitle="Enter the 6-digit verification code sent to"
        email={email.trim()}
        otp={otp}
        onOtpChange={setOtp}
        onSubmit={handleVerifySignupOtp}
        onResend={() => handleSendSignupOtp()}
        onEdit={() => setSignupStep('form')}
        editLabel="Edit details"
        onBack={() => switchMode('signup')}
        backLabel="Back to Sign Up"
        submitLabel="Verify OTP & Create Account"
        submittingLabel="Verifying OTP..."
        loading={loading}
        resendCooldown={resendCooldown}
      />
    );
  }

  return (
    <div className="auth-form">
      <div className="auth-mode-tabs" role="tablist" aria-label="Authentication mode">
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'signin'}
          className={`auth-mode-tab ${mode === 'signin' ? 'active' : ''}`}
          onClick={() => switchMode('signin')}
          disabled={isBusy}
        >
          Sign In
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === 'signup'}
          className={`auth-mode-tab ${mode === 'signup' ? 'active' : ''}`}
          onClick={() => switchMode('signup')}
          disabled={isBusy}
        >
          Sign Up
        </button>
      </div>

      <form key={`${mode}-form`} onSubmit={handleSubmit} autoComplete="off">
          {mode === 'signup' && (
            <div className="form-group">
              <label htmlFor="signup-name">Full Name</label>
              <div className="auth-input-wrap">
                <span className="auth-input-icon"><UserIcon /></span>
                <input
                  id="signup-name"
                  name="signup_full_name"
                  type="text"
                  placeholder="Enter your name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  disabled={isBusy}
                  readOnly={!inputsUnlocked}
                  onFocus={() => setInputsUnlocked(true)}
                  onPointerDown={() => setInputsUnlocked(true)}
                  autoComplete="off"
                />
              </div>
            </div>
          )}

          <div className="form-group">
            <label htmlFor={`${mode}-email`}>Email ID</label>
            <div className="auth-input-wrap">
              <span className="auth-input-icon"><MailIcon /></span>
              <input
                id={`${mode}-email`}
                name={`${mode}_email_address`}
                type="email"
                required
                placeholder="name@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                disabled={isBusy}
                readOnly={!inputsUnlocked}
                onFocus={() => setInputsUnlocked(true)}
                onPointerDown={() => setInputsUnlocked(true)}
                autoComplete="off"
              />
            </div>
          </div>

          <div className="form-group">
            <div className="auth-label-row">
              <label htmlFor={`${mode}-password`}>Password</label>
              {mode === 'signin' && (
                <button
                  type="button"
                  className="auth-forgot-link"
                  onClick={openForgotPassword}
                  disabled={isBusy}
                >
                  Forgot password?
                </button>
              )}
            </div>
            <div className="auth-input-wrap">
              <span className="auth-input-icon"><LockIcon /></span>
              <input
                id={`${mode}-password`}
                name={`${mode}_account_secret`}
                type={showPassword ? 'text' : 'password'}
                required
                minLength={mode === 'signup' ? 8 : undefined}
                placeholder={mode === 'signup' ? 'Minimum 8 characters' : 'Enter your password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={isBusy}
                readOnly={!inputsUnlocked}
                onFocus={() => setInputsUnlocked(true)}
                onPointerDown={() => setInputsUnlocked(true)}
                autoComplete={mode === 'signup' ? 'new-password' : 'off'}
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
                ? 'Sending OTP...'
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
        onClick={handleGoogleLogin}
        disabled={isBusy}
      >
        <GoogleIcon />
        <span>{googleLoading ? 'Connecting to Google...' : 'Continue with Google'}</span>
      </button>
    </div>
  );
};

export default Login;
