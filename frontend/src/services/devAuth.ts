/**
 * Local development authentication state helper.
 *
 * Strictly isolated from future Amazon Cognito JWT authentication.
 * Never hardcodes a permanent user ID; resolves a persisted demo user
 * via POST /api/v1/auth/dev-bootstrap in development environments only.
 */

import { ApiFamily, ApiUser, DevBootstrapResponse } from '@/types/api';
import { ApiError, apiClient } from '@/services/api';
import { clearLocalSession } from '@/services/authSession';
import { getAuthMode, isDevAuthEnabled } from '@/services/cognitoConfig';

const DEV_USER_STORAGE_KEY = 'andaaz_se_dev_user_id';
const DEV_SESSION_CACHE_KEY = 'andaaz_se_dev_session';

let memoryUserId: string | null = null;
let cachedBootstrap: DevBootstrapResponse | null = null;
let pendingBootstrap: Promise<DevBootstrapResponse> | null = null;

function readStorage(key: string): string | null {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage) {
      return window.sessionStorage.getItem(key);
    }
  } catch {
    // Ignore storage restriction errors in sandboxed contexts.
  }
  return null;
}

function writeStorage(key: string, value: string | null): void {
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

function readStoredUserId(): string | null {
  return readStorage(DEV_USER_STORAGE_KEY) ?? memoryUserId;
}

function readStoredSession(): DevBootstrapResponse | null {
  if (cachedBootstrap) {
    return cachedBootstrap;
  }
  const raw = readStorage(DEV_SESSION_CACHE_KEY);
  if (!raw) {
    return null;
  }
  try {
    const parsed = JSON.parse(raw) as DevBootstrapResponse;
    if (parsed?.user?.user_id && parsed.user.user_id === readStoredUserId()) {
      cachedBootstrap = parsed;
      return parsed;
    }
  } catch {
    writeStorage(DEV_SESSION_CACHE_KEY, null);
  }
  return null;
}

function persistSession(response: DevBootstrapResponse): void {
  cachedBootstrap = response;
  memoryUserId = response.user.user_id;
  writeStorage(DEV_USER_STORAGE_KEY, response.user.user_id);
  writeStorage(DEV_SESSION_CACHE_KEY, JSON.stringify(response));
}

export function getActiveDevUserId(): string | null {
  return readStoredUserId();
}

export function hasActiveDevSession(): boolean {
  return Boolean(readStoredUserId());
}

export function getCachedDevSession(): DevBootstrapResponse | null {
  return readStoredSession();
}

export function setActiveDevUserId(userId: string): void {
  memoryUserId = userId;
  writeStorage(DEV_USER_STORAGE_KEY, userId);
}

export function updateCachedDevUser(user: ApiUser): void {
  const existing = readStoredSession();
  if (existing && existing.user.user_id === user.user_id) {
    persistSession({
      ...existing,
      user,
    });
  }
}

export function clearDevSession(): void {
  cachedBootstrap = null;
  pendingBootstrap = null;
  memoryUserId = null;
  writeStorage(DEV_USER_STORAGE_KEY, null);
  writeStorage(DEV_SESSION_CACHE_KEY, null);
}

export function getAuthHeaders(): Record<string, string> {
  // Future Cognito phase will return Authorization: Bearer <id_or_access_token>.
  const devUserId = readStoredUserId();
  if (!devUserId) {
    return {};
  }
  return { 'X-Dev-User-Id': devUserId };
}

export async function bootstrapDevSession(
  forceRefresh = false
): Promise<DevBootstrapResponse> {
  if (!isDevAuthEnabled()) {
    throw new ApiError(
      'Local development authentication is disabled in this environment.',
      401
    );
  }

  const existing = !forceRefresh ? readStoredSession() : null;
  if (existing && readStoredUserId() === existing.user.user_id) {
    return existing;
  }

  if (!forceRefresh && pendingBootstrap) {
    return pendingBootstrap;
  }

  pendingBootstrap = apiClient
    .post<DevBootstrapResponse>('/auth/dev-bootstrap', undefined, { includeAuth: false })
    .then((response) => {
      persistSession(response);
      return response;
    })
    .finally(() => {
      pendingBootstrap = null;
    });

  return pendingBootstrap;
}

export async function withDevSession<T>(
  action: (session: { user: ApiUser; families: ApiFamily[] }) => Promise<T>
): Promise<T> {
  const mode = getAuthMode();
  if (mode === 'cognito' || mode === 'local') {
    try {
      const [me, families] = await Promise.all([
        apiClient.get<{ user: ApiUser; auth_mode: string }>('/auth/me'),
        apiClient.get<ApiFamily[]>('/families'),
      ]);
      return await action({ user: me.user, families });
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 401) {
        clearDevSession();
        clearLocalSession();
        throw new ApiError(
          mode === 'cognito'
            ? 'Your Cognito session has expired or is invalid. Please sign in again.'
            : 'Your session has expired or is invalid. Please sign in again.',
          401,
          err.detail
        );
      }
      throw err;
    }
  }

  const session = await bootstrapDevSession();
  try {
    return await action({
      user: session.user,
      families: session.families,
    });
  } catch (err: unknown) {
    if (err instanceof ApiError && err.status === 401) {
      clearDevSession();
      throw new ApiError(
        'Your development session is missing or expired. Please sign in again.',
        401,
        err.detail
      );
    }
    throw err;
  }
}
