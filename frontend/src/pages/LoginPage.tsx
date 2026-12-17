import { FormEvent, useEffect, useState } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Info,
  Loader2,
  LogIn,
  LogOut,
  ShieldCheck,
  UserPlus,
} from 'lucide-react';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { getAuthMode } from '@/services/cognitoConfig';
import {
  confirmCognitoSignUp,
  getLocalSessionEmail,
  hasActiveLocalSession,
  loginWithPassword,
  registerWithPassword,
  restoreAuthSession,
  signInWithCognito,
  signOutSession,
  signUpWithCognito,
} from '@/services/authSession';
import {
  bootstrapDevSession,
  getCachedDevSession,
  hasActiveDevSession,
} from '@/services/devAuth';

interface LocationState {
  from?: string;
}

type CognitoTab = 'signin' | 'signup' | 'confirm';

export function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();

  const inviteCode = searchParams.get('invite') || searchParams.get('code');
  const inviteFamilyId = searchParams.get('family');
  const inviteToken = searchParams.get('token');
  const defaultRedirectFromInvite =
    inviteCode || inviteToken
      ? `/join?${new URLSearchParams({
          ...(inviteFamilyId ? { family: inviteFamilyId } : {}),
          ...(inviteToken ? { token: inviteToken } : {}),
          ...(!inviteToken && inviteCode ? { code: inviteCode } : {}),
        }).toString()}`
      : '/';
  const redirectTarget = (location.state as LocationState | null)?.from || defaultRedirectFromInvite;
  const authMode = getAuthMode();

  // Cognito form state (password is never persisted outside submit)
  const [cognitoTab, setCognitoTab] = useState<CognitoTab>('signin');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmationCode, setConfirmationCode] = useState('');

  const [sessionActive, setSessionActive] = useState<boolean>(() => {
    if (authMode === 'local') {
      return hasActiveLocalSession();
    }
    if (authMode === 'development') {
      return hasActiveDevSession();
    }
    return false;
  });
  const [activeUserEmail, setActiveUserEmail] = useState<string | null>(() => {
    if (authMode === 'local') {
      return getLocalSessionEmail();
    }
    if (authMode === 'development') {
      return getCachedDevSession()?.user.email ?? null;
    }
    return null;
  });

  const [loading, setLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  useEffect(() => {
    if (authMode !== 'cognito') {
      return;
    }
    let active = true;
    void restoreAuthSession().then((hasSession) => {
      if (active) {
        setSessionActive(hasSession);
      }
    });
    return () => {
      active = false;
    };
  }, [authMode]);

  const targetAfterLogin = redirectTarget === '/login' ? '/' : redirectTarget;

  const handleCognitoSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (loading) {
      return;
    }
    setErrorMessage(null);
    setSuccessMessage(null);

    const cleanedEmail = email.trim().toLowerCase();
    if (!cleanedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanedEmail)) {
      setErrorMessage('Please enter a valid email address.');
      return;
    }

    setLoading(true);
    try {
      if (cognitoTab === 'signin') {
        if (!password) {
          throw new Error('Please enter your password.');
        }
        const res = await signInWithCognito(cleanedEmail, password);
        setPassword('');
        if (res.status === 'CONFIRM_SIGN_UP') {
          setCognitoTab('confirm');
          setSuccessMessage(
            'Your account requires email verification. Enter the confirmation code sent to your email.'
          );
          return;
        }
        setSessionActive(true);
        setActiveUserEmail(cleanedEmail);
        navigate(targetAfterLogin, { replace: true });
        return;
      }

      if (cognitoTab === 'signup') {
        if (name.trim().length < 2) {
          throw new Error('Please enter your full name (at least 2 characters).');
        }
        if (password.length < 8) {
          throw new Error('Password must be at least 8 characters.');
        }
        const res = await signUpWithCognito(name, cleanedEmail, password);
        setPassword('');
        if (res.requiresConfirmation) {
          setCognitoTab('confirm');
          setSuccessMessage(
            'Account created. Enter the verification code sent to your email to activate sign-in.'
          );
        } else {
          setCognitoTab('signin');
          setSuccessMessage('Account created. You can now sign in.');
        }
        return;
      }

      if (!confirmationCode.trim()) {
        throw new Error('Enter the verification code from your email.');
      }
      await confirmCognitoSignUp(cleanedEmail, confirmationCode);
      setConfirmationCode('');
      setCognitoTab('signin');
      setSuccessMessage('Email verified! Sign in with your email and password.');
    } catch (err: unknown) {
      setErrorMessage(
        err instanceof Error ? err.message : 'Cognito authentication request failed.'
      );
    } finally {
      setLoading(false);
    }
  };

  const handleLocalSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (loading) {
      return;
    }
    setErrorMessage(null);
    setSuccessMessage(null);

    const cleanedEmail = email.trim().toLowerCase();
    if (!cleanedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanedEmail)) {
      setErrorMessage('Please enter a valid email address.');
      return;
    }

    if (cognitoTab === 'signup') {
      if (name.trim().length < 2) {
        setErrorMessage('Please enter your full name (at least 2 characters).');
        return;
      }
      if (password.length < 8) {
        setErrorMessage('Password must be at least 8 characters.');
        return;
      }
    } else if (!password) {
      setErrorMessage('Please enter your password.');
      return;
    }

    setLoading(true);
    try {
      const response =
        cognitoTab === 'signup'
          ? await registerWithPassword({
              name: name.trim(),
              email: cleanedEmail,
              password,
            })
          : await loginWithPassword({
              email: cleanedEmail,
              password,
            });
      setPassword('');
      setSessionActive(true);
      setActiveUserEmail(response.user.email);
      navigate(targetAfterLogin, { replace: true });
    } catch (err: unknown) {
      setErrorMessage(
        err instanceof Error ? err.message : 'Authentication request failed.'
      );
    } finally {
      setLoading(false);
    }
  };

  const handleDevBootstrapSignIn = async () => {
    if (loading) {
      return;
    }
    setLoading(true);
    setErrorMessage(null);
    setSuccessMessage(null);

    try {
      const session = await bootstrapDevSession(true);
      setSessionActive(true);
      setActiveUserEmail(session.user.email);
      setSuccessMessage(
        `Signed in via development bootstrap as ${session.user.name} (${session.user.email}).`
      );
      navigate(targetAfterLogin, { replace: true });
    } catch (err: unknown) {
      setSessionActive(false);
      setActiveUserEmail(null);
      setErrorMessage(
        err instanceof Error
          ? err.message
          : 'Unable to reach the development bootstrap endpoint.'
      );
    } finally {
      setLoading(false);
    }
  };

  const handleSignOut = async () => {
    setLoading(true);
    try {
      await signOutSession();
      setSessionActive(false);
      setActiveUserEmail(null);
      setErrorMessage(null);
      setSuccessMessage('Signed out cleanly.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <Card className="p-6 sm:p-8">
      <div className="inline-flex items-center gap-1.5 rounded-full bg-sage-light px-3 py-1 text-xs font-medium text-sage">
        <ShieldCheck className="h-3.5 w-3.5" />
        {authMode === 'cognito'
          ? 'Amazon Cognito Authentication'
          : authMode === 'local'
            ? 'Email & Password Sign-In'
            : authMode === 'development'
              ? 'Local Development Authentication'
              : 'Authentication Configuration Required'}
      </div>

      <h1 className="mt-4 font-serif text-2xl font-semibold text-espresso">
        Welcome to your family kitchen
      </h1>
      <p className="mt-2 text-sm leading-relaxed text-ink/75">
        {authMode === 'cognito' || authMode === 'local'
          ? 'Sign in or create an account to preserve and share your family recipes.'
          : authMode === 'development'
            ? 'Start a local development session with the persisted demo family owner from FastAPI.'
            : 'Authentication must be configured before signing in.'}
      </p>

      {inviteCode || inviteToken ? (
        <div className="mt-4 rounded-xl border border-sage/35 bg-sage-light px-3.5 py-2.5 text-xs text-espresso">
          Invitation link detected. Sign in to continue to your Family Circle.
        </div>
      ) : null}

      {errorMessage ? (
        <div
          role="alert"
          className="mt-4 flex items-start gap-2.5 rounded-xl border border-terracotta/40 bg-terracotta/10 px-3.5 py-2.5 text-xs text-terracotta-dark sm:text-sm"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{errorMessage}</span>
        </div>
      ) : null}

      {successMessage ? (
        <div
          role="status"
          className="mt-4 flex items-start gap-2.5 rounded-xl border border-sage/40 bg-sage-light px-3.5 py-2.5 text-xs text-espresso sm:text-sm"
        >
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-sage" />
          <span>{successMessage}</span>
        </div>
      ) : null}

      {sessionActive ? (
        <div className="mt-6 space-y-3">
          <div className="rounded-xl border border-sand/50 bg-ivory/70 p-3.5 text-xs text-ink/80">
            Active session
            {activeUserEmail ? (
              <>
                {' '}
                for <strong className="text-espresso">{activeUserEmail}</strong>
              </>
            ) : null}
            .
          </div>
          <Button
            variant="primary"
            className="w-full py-3"
            onClick={() => navigate(targetAfterLogin)}
          >
            Continue to Family Cookbook
            <ArrowRight className="h-4 w-4" />
          </Button>
          <Button
            variant="outline"
            className="w-full"
            disabled={loading}
            onClick={() => void handleSignOut()}
          >
            <LogOut className="h-4 w-4" />
            Sign Out
          </Button>
        </div>
      ) : authMode === 'local' ? (
        <div className="mt-6 space-y-4">
          <div className="flex rounded-xl border border-sand/45 bg-ivory p-1">
            {(['signin', 'signup'] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                onClick={() => {
                  setCognitoTab(tab);
                  setErrorMessage(null);
                  setSuccessMessage(null);
                }}
                className={`flex-1 rounded-lg py-2 text-xs font-semibold transition-colors ${
                  cognitoTab === tab
                    ? 'bg-paper text-espresso shadow-sm'
                    : 'text-ink/65 hover:text-espresso'
                }`}
              >
                {tab === 'signin' ? 'Sign In' : 'Create Account'}
              </button>
            ))}
          </div>

          <form onSubmit={(e) => void handleLocalSubmit(e)} className="space-y-4" noValidate>
            {cognitoTab === 'signup' ? (
              <div>
                <label htmlFor="local-name" className="block text-sm font-medium text-espresso">
                  Full name
                </label>
                <input
                  id="local-name"
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g., Priya Mehta"
                  className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none"
                />
              </div>
            ) : null}

            <div>
              <label htmlFor="local-email" className="block text-sm font-medium text-espresso">
                Email address
              </label>
              <input
                id="local-email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="priya.mehta@example.com"
                className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="local-password" className="block text-sm font-medium text-espresso">
                Password
              </label>
              <input
                id="local-password"
                type="password"
                autoComplete={cognitoTab === 'signin' ? 'current-password' : 'new-password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="At least 8 characters"
                className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none"
              />
            </div>

            <Button type="submit" variant="primary" disabled={loading} className="w-full py-3">
              {loading ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : cognitoTab === 'signup' ? (
                <UserPlus className="h-4 w-4" />
              ) : (
                <LogIn className="h-4 w-4" />
              )}
              {cognitoTab === 'signin' ? 'Sign In' : 'Create Account'}
            </Button>
          </form>
        </div>
      ) : authMode === 'cognito' ? (
        <div className="mt-6 space-y-4">
          <div className="flex rounded-xl border border-sand/45 bg-ivory p-1">
            {(['signin', 'signup', 'confirm'] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                onClick={() => {
                  setCognitoTab(tab);
                  setErrorMessage(null);
                  setSuccessMessage(null);
                }}
                className={`flex-1 rounded-lg py-2 text-xs font-semibold transition-colors ${
                  cognitoTab === tab
                    ? 'bg-paper text-espresso shadow-sm'
                    : 'text-ink/65 hover:text-espresso'
                }`}
              >
                {tab === 'signin' ? 'Sign In' : tab === 'signup' ? 'Sign Up' : 'Verify Code'}
              </button>
            ))}
          </div>

          <form onSubmit={(e) => void handleCognitoSubmit(e)} className="space-y-4" noValidate>
            {cognitoTab === 'signup' ? (
              <div>
                <label htmlFor="cognito-name" className="block text-sm font-medium text-espresso">
                  Full name
                </label>
                <input
                  id="cognito-name"
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g., Priya Mehta"
                  className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none"
                />
              </div>
            ) : null}

            <div>
              <label htmlFor="cognito-email" className="block text-sm font-medium text-espresso">
                Email address
              </label>
              <input
                id="cognito-email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="priya.mehta@example.com"
                className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none"
              />
            </div>

            {cognitoTab === 'confirm' ? (
              <div>
                <label htmlFor="cognito-code" className="block text-sm font-medium text-espresso">
                  Verification code
                </label>
                <input
                  id="cognito-code"
                  type="text"
                  value={confirmationCode}
                  onChange={(e) => setConfirmationCode(e.target.value)}
                  placeholder="6-digit code from email"
                  className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none"
                />
              </div>
            ) : (
              <div>
                <label
                  htmlFor="cognito-password"
                  className="block text-sm font-medium text-espresso"
                >
                  Password
                </label>
                <input
                  id="cognito-password"
                  type="password"
                  autoComplete={cognitoTab === 'signin' ? 'current-password' : 'new-password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="At least 8 characters"
                  className="mt-1.5 w-full rounded-xl border border-sand/60 bg-ivory/60 px-3.5 py-2.5 text-sm text-ink focus:border-terracotta focus:outline-none"
                />
              </div>
            )}

            <Button type="submit" variant="primary" disabled={loading} className="w-full py-3">
              {loading ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : cognitoTab === 'signup' ? (
                <UserPlus className="h-4 w-4" />
              ) : (
                <LogIn className="h-4 w-4" />
              )}
              {cognitoTab === 'signin'
                ? 'Sign In with Cognito'
                : cognitoTab === 'signup'
                  ? 'Create Account'
                  : 'Confirm Email Code'}
            </Button>
          </form>
        </div>
      ) : authMode === 'development' ? (
        <div className="mt-4 space-y-4">
          <div
            role="note"
            className="flex items-start gap-2.5 rounded-xl border border-sand/50 bg-ivory/80 px-3.5 py-3 text-xs leading-relaxed text-ink/80"
          >
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-terracotta" />
            <div>
              <strong className="text-espresso">Development-Only Sign-In:</strong> Cognito User Pool
              env vars are not configured. Clicking below calls{' '}
              <code className="font-mono">POST /api/v1/auth/dev-bootstrap</code> to resolve the
              fixed local demo user and attach <code className="font-mono">X-Dev-User-Id</code>.
            </div>
          </div>

          <Button
            variant="primary"
            className="w-full py-3"
            disabled={loading}
            onClick={() => void handleDevBootstrapSignIn()}
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <LogIn className="h-4 w-4" />
            )}
            {loading ? 'Starting Development Session...' : 'Sign In with Development User'}
          </Button>
        </div>
      ) : (
        <div
          role="alert"
          className="mt-5 rounded-xl border border-terracotta/40 bg-terracotta/10 p-4 text-xs leading-relaxed text-terracotta-dark"
        >
          Amazon Cognito is not configured (<code className="font-mono">VITE_COGNITO_USER_POOL_ID</code>{' '}
          and <code className="font-mono">VITE_COGNITO_USER_POOL_CLIENT_ID</code> missing) and
          development authentication is disabled.
        </div>
      )}
    </Card>
  );
}
