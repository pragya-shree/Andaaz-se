import { Amplify } from 'aws-amplify';

export interface CognitoFrontendConfig {
  region: string;
  userPoolId: string;
  userPoolClientId: string;
}

let amplifyConfiguredFor: string | null = null;

export function getCognitoConfig(): CognitoFrontendConfig | null {
  const userPoolId = import.meta.env.VITE_COGNITO_USER_POOL_ID?.trim() ?? '';
  const userPoolClientId = import.meta.env.VITE_COGNITO_USER_POOL_CLIENT_ID?.trim() ?? '';
  const region = import.meta.env.VITE_AWS_REGION?.trim() || 'us-east-1';

  if (!userPoolId || !userPoolClientId) {
    return null;
  }

  return { region, userPoolId, userPoolClientId };
}

export function isCognitoConfigured(): boolean {
  return getCognitoConfig() !== null;
}

export function isDevAuthEnabled(): boolean {
  return Boolean(import.meta.env.DEV) && import.meta.env.VITE_ENABLE_DEV_AUTH === 'true';
}

export type FrontendAuthMode = 'cognito' | 'local' | 'development' | 'unconfigured';

export function getAuthMode(): FrontendAuthMode {
  if (isCognitoConfigured()) {
    return 'cognito';
  }
  const explicitMode = import.meta.env.VITE_AUTH_MODE?.trim().toLowerCase();
  if (explicitMode === 'local') {
    return 'local';
  }
  if (isDevAuthEnabled()) {
    return 'development';
  }
  return 'local';
}

export function ensureAmplifyConfigured(): boolean {
  const config = getCognitoConfig();
  if (!config) {
    return false;
  }

  const key = `${config.region}:${config.userPoolId}:${config.userPoolClientId}`;
  if (amplifyConfiguredFor === key) {
    return true;
  }

  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId: config.userPoolId,
        userPoolClientId: config.userPoolClientId,
      },
    },
  });
  amplifyConfiguredFor = key;
  return true;
}
