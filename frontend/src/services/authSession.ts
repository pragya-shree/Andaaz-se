import {
  confirmSignUp,
  fetchAuthSession,
  signIn,
  signOut,
  signUp,
} from 'aws-amplify/auth';
import {
  ensureAmplifyConfigured,
  getAuthMode,
  isCognitoConfigured,
} from '@/services/cognitoConfig';
import { clearDevSession, getAuthHeaders as getDevAuthHeaders, hasActiveDevSession } from '@/services/devAuth';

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

  if (mode === 'development') {
    return hasActiveDevSession();
  }

  return false;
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
  if (isCognitoConfigured()) {
    ensureAmplifyConfigured();
    try {
      await signOut();
    } catch {
      // Clear local state even if remote revocation fails offline.
    }
  }
}
