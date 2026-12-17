import {
  confirmSignUp,
  fetchAuthSession,
  signIn,
  signOut,
  signUp,
} from 'aws-amplify/auth';
import { apiClient } from '@/services/api';
import {
  ensureAmplifyConfigured,
  getAuthMode,
  isCognitoConfigured,
} from '@/services/cognitoConfig';
import {
  clearDevSession,
  getAuthHeaders as getDevAuthHeaders,
  hasActiveDevSession,
} from '@/services/devAuth';
import {
  AuthTokenResponse,
  ChangePasswordPayload,
  LocalLoginPayload,
  LocalRegisterPayload,
} from '@/types/api';

const LOCAL_ACCESS_TOKEN_KEY = 'andaaz_se_local_access_token';
const LOCAL_TOKEN_EXP_KEY = 'andaaz_se_local_token_exp';
const LOCAL_USER_EMAIL_KEY = 'andaaz_se_local_user_email';

let memoryLocalToken: string | null = null;
let memoryLocalTokenExp: number | null = null;
let memoryLocalUserEmail: string | null = null;

function readSessionValue(key: string): string | null {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      return window.sessionStorage.getItem(key);
    }
  } catch {
    // Ignore storage restriction errors in sandboxed contexts.
  }
  return null;
}

function writeSessionValue(key: string, value: string | null): void {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      if (value !== null) {
        window.sessionStorage.setItem(key, value);
      } else {
        window.sessionStorage.removeItem(key);
      }
    }
  } catch {
    // Ignore storage restriction errors in sandboxed contexts.
  }
}

function decodeJwtExpiryMs(token: string): number | null {
  try {
    const parts = token.split('.');
    if (parts.length !== 3) {
      return null;
    }
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), '=');
    const parsed = JSON.parse(atob(padded)) as { exp?: unknown };
    if (typeof parsed.exp === 'number' && Number.isFinite(parsed.exp)) {
      return parsed.exp * 1000;
    }
  } catch {
    return null;
  }
  return null;
}

function persistLocalAuthResponse(response: AuthTokenResponse): void {
  const tokenExpMs =
    decodeJwtExpiryMs(response.access_token) ??
    Date.now() + Math.max(60, response.expires_in) * 1000;

  memoryLocalToken = response.access_token;
  memoryLocalTokenExp = tokenExpMs;
  memoryLocalUserEmail = response.user.email;

  writeSessionValue(LOCAL_ACCESS_TOKEN_KEY, response.access_token);
  writeSessionValue(LOCAL_TOKEN_EXP_KEY, String(tokenExpMs));
  writeSessionValue(LOCAL_USER_EMAIL_KEY, response.user.email);
}

export function clearLocalSession(): void {
  memoryLocalToken = null;
  memoryLocalTokenExp = null;
  memoryLocalUserEmail = null;
  writeSessionValue(LOCAL_ACCESS_TOKEN_KEY, null);
  writeSessionValue(LOCAL_TOKEN_EXP_KEY, null);
  writeSessionValue(LOCAL_USER_EMAIL_KEY, null);
}

function readValidLocalToken(): string | null {
  const token = readSessionValue(LOCAL_ACCESS_TOKEN_KEY) ?? memoryLocalToken;
  if (!token) {
    return null;
  }

  const rawExp = readSessionValue(LOCAL_TOKEN_EXP_KEY);
  const expMs =
    (rawExp ? Number(rawExp) : null) ?? memoryLocalTokenExp ?? decodeJwtExpiryMs(token);

  if (expMs !== null && Number.isFinite(expMs) && expMs <= Date.now() + 5_000) {
    clearLocalSession();
    return null;
  }
  return token;
}

export function hasActiveLocalSession(): boolean {
  return Boolean(readValidLocalToken());
}

export function getLocalSessionEmail(): string | null {
  if (!readValidLocalToken()) {
    return null;
  }
  return readSessionValue(LOCAL_USER_EMAIL_KEY) ?? memoryLocalUserEmail;
}

export interface CognitoSignInResult {
  status: 'SIGNED_IN' | 'CONFIRM_SIGN_UP';
}

export interface CognitoSignUpResult {
  isSignUpComplete: boolean;
  requiresConfirmation: boolean;
}

export async function getSessionAuthHeaders(): Promise<Record<string, string>> {
  const mode = getAuthMode();

  if (mode === 'cognito') {
    ensureAmplifyConfigured();
    try {
      const session = await fetchAuthSession();
      const accessToken = session.tokens?.accessToken?.toString();
      if (accessToken) {
        return { Authorization: `Bearer ${accessToken}` };
      }
    } catch {
      return {};
    }
    return {};
  }

  if (mode === 'local') {
    const token = readValidLocalToken();
    if (token) {
      return { Authorization: `Bearer ${token}` };
    }
    return {};
  }

  if (mode === 'development') {
    return getDevAuthHeaders();
  }

  return {};
}

export async function restoreAuthSession(): Promise<boolean> {
  const mode = getAuthMode();

  if (mode === 'cognito') {
    ensureAmplifyConfigured();
    try {
      const session = await fetchAuthSession();
      return Boolean(session.tokens?.accessToken);
    } catch {
      return false;
    }
  }

  if (mode === 'local') {
    return hasActiveLocalSession();
  }

  if (mode === 'development') {
    return hasActiveDevSession();
  }

  return false;
}

export async function registerWithPassword(
  payload: LocalRegisterPayload
): Promise<AuthTokenResponse> {
  const response = await apiClient.post<AuthTokenResponse>(
    '/auth/register',
    {
      name: payload.name.trim(),
      email: payload.email.trim().toLowerCase(),
      password: payload.password,
      ...(payload.preferred_language
        ? { preferred_language: payload.preferred_language.trim() }
        : {}),
    },
    { includeAuth: false }
  );
  persistLocalAuthResponse(response);
  return response;
}

export async function loginWithPassword(
  payload: LocalLoginPayload
): Promise<AuthTokenResponse> {
  const response = await apiClient.post<AuthTokenResponse>(
    '/auth/login',
    {
      email: payload.email.trim().toLowerCase(),
      password: payload.password,
    },
    { includeAuth: false }
  );
  persistLocalAuthResponse(response);
  return response;
}

export async function changeLocalPassword(
  payload: ChangePasswordPayload
): Promise<AuthTokenResponse> {
  const response = await apiClient.post<AuthTokenResponse>('/auth/change-password', payload);
  persistLocalAuthResponse(response);
  return response;
}

export async function signInWithCognito(
  email: string,
  password: string
): Promise<CognitoSignInResult> {
  if (!ensureAmplifyConfigured()) {
    throw new Error('Amazon Cognito is not configured in this environment.');
  }

  const result = await signIn({
    username: email.trim().toLowerCase(),
    password,
  });

  if (result.nextStep?.signInStep === 'CONFIRM_SIGN_UP') {
    return { status: 'CONFIRM_SIGN_UP' };
  }

  if (!result.isSignedIn) {
    throw new Error(
      `Additional verification step required (${result.nextStep?.signInStep ?? 'UNKNOWN'}).`
    );
  }

  return { status: 'SIGNED_IN' };
}

export async function signUpWithCognito(
  name: string,
  email: string,
  password: string
): Promise<CognitoSignUpResult> {
  if (!ensureAmplifyConfigured()) {
    throw new Error('Amazon Cognito is not configured in this environment.');
  }

  const normalizedEmail = email.trim().toLowerCase();
  const result = await signUp({
    username: normalizedEmail,
    password,
    options: {
      userAttributes: {
        email: normalizedEmail,
        name: name.trim(),
      },
    },
  });

  return {
    isSignUpComplete: result.isSignUpComplete,
    requiresConfirmation: result.nextStep?.signUpStep === 'CONFIRM_SIGN_UP',
  };
}

export async function confirmCognitoSignUp(
  email: string,
  confirmationCode: string
): Promise<void> {
  if (!ensureAmplifyConfigured()) {
    throw new Error('Amazon Cognito is not configured in this environment.');
  }

  await confirmSignUp({
    username: email.trim().toLowerCase(),
    confirmationCode: confirmationCode.trim(),
  });
}

export async function signOutSession(): Promise<void> {
  clearDevSession();
  clearLocalSession();
  if (isCognitoConfigured()) {
    ensureAmplifyConfigured();
    try {
      await signOut();
    } catch {
      // Clear local state even if remote revocation fails offline.
    }
  }
}
