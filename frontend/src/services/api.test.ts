import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, apiClient, getApiBaseUrl } from '@/services/api';
import {
  bootstrapDevSession,
  clearDevSession,
  getActiveDevUserId,
  getAuthHeaders,
  getCachedDevSession,
  setActiveDevUserId,
  withDevSession,
} from '@/services/devAuth';

function makeJsonResponse(data: unknown, status = 200): Response {
  return new Response(data === undefined ? null : JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('apiClient and devAuth', () => {
  beforeEach(() => {
    clearDevSession();
    vi.restoreAllMocks();
  });

  it('attaches X-Dev-User-Id header for authenticated calls and supports GET/POST/PATCH/DELETE', async () => {
    setActiveDevUserId('user-dev-123');
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(makeJsonResponse({ ok: true }, 200))
      .mockResolvedValueOnce(makeJsonResponse({ id: '1' }, 201))
      .mockResolvedValueOnce(makeJsonResponse({ id: '1', updated: true }, 200))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    await apiClient.get('/families');
    await apiClient.post('/families', { family_name: 'Mehta Kitchen' });
    await apiClient.patch('/families/1', { require_owner_approval: false });
    await apiClient.delete('/recipes/1');

    const base = getApiBaseUrl();
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      `${base}/families`,
      expect.objectContaining({
        method: 'GET',
        headers: expect.objectContaining({ 'X-Dev-User-Id': 'user-dev-123' }),
      })
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      `${base}/families`,
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ family_name: 'Mehta Kitchen' }),
        headers: expect.objectContaining({
          'Content-Type': 'application/json',
          'X-Dev-User-Id': 'user-dev-123',
        }),
      })
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      `${base}/families/1`,
      expect.objectContaining({ method: 'PATCH' })
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      4,
      `${base}/recipes/1`,
      expect.objectContaining({ method: 'DELETE' })
    );
  });

  it('surfaces backend error details and network failures without falling back to mock data', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(makeJsonResponse({ detail: 'Only the family owner can update.' }, 403))
      .mockResolvedValueOnce(
        makeJsonResponse({ detail: [{ msg: 'Field required' }] }, 422)
      )
      .mockRejectedValueOnce(new TypeError('Failed to fetch'));

    await expect(apiClient.patch('/families/1', {})).rejects.toMatchObject({
      name: 'ApiError',
      status: 403,
      message: 'Only the family owner can update.',
    });

    await expect(apiClient.post('/families', {})).rejects.toMatchObject({
      name: 'ApiError',
      status: 422,
      message: 'Field required',
    });

    await expect(apiClient.get('/families')).rejects.toBeInstanceOf(ApiError);
  });

  it('bootstraps the fixed dev user without sending auth headers and caches session', async () => {
    const bootstrapPayload = {
      user: {
        user_id: 'boot-user-1',
        name: 'Kamla Mehta (Dadi)',
        email: 'kamla.mehta@example.com',
        preferred_language: 'Hindi',
        created_at: '2026-12-17T00:00:00Z',
        updated_at: '2026-12-17T00:00:00Z',
      },
      families: [],
      auth_mode: 'development-header',
      dev_auth_header: 'X-Dev-User-Id',
    };

    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(makeJsonResponse(bootstrapPayload, 200));

    const result = await bootstrapDevSession();
    expect(result.user.user_id).toBe('boot-user-1');
    expect(getActiveDevUserId()).toBe('boot-user-1');
    expect(getAuthHeaders()).toEqual({ 'X-Dev-User-Id': 'boot-user-1' });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    const requestHeaders = (fetchMock.mock.calls[0]?.[1]?.headers ?? {}) as Record<
      string,
      string
    >;
    expect(requestHeaders['X-Dev-User-Id']).toBeUndefined();

    // Second call uses cached session without another fetch
    const cached = await bootstrapDevSession();
    expect(cached.user.user_id).toBe('boot-user-1');
    expect(getCachedDevSession()?.user.email).toBe('kamla.mehta@example.com');
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('clears expired dev session on 401 inside withDevSession', async () => {
    const bootstrapPayload = {
      user: {
        user_id: 'boot-user-1',
        name: 'Kamla Mehta (Dadi)',
        email: 'kamla.mehta@example.com',
        preferred_language: 'Hindi',
        created_at: '2026-12-17T00:00:00Z',
        updated_at: '2026-12-17T00:00:00Z',
      },
      families: [],
      auth_mode: 'development-header',
      dev_auth_header: 'X-Dev-User-Id',
    };

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      makeJsonResponse(bootstrapPayload, 200)
    );

    await expect(
      withDevSession(async () => {
        throw new ApiError('Authenticated user could not be verified.', 401);
      })
    ).rejects.toMatchObject({
      status: 401,
      message: 'Your development session is missing or expired. Please sign in again.',
    });

    expect(getActiveDevUserId()).toBeNull();
    expect(getAuthHeaders()).toEqual({});
  });
});
