import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ProtectedRoute } from '@/components/ProtectedRoute';
import { LoginPage } from '@/pages/LoginPage';
import { ProfileSettingsPage } from '@/pages/ProfileSettingsPage';
import { apiClient } from '@/services/api';
import {
  clearLocalSession,
  hasActiveLocalSession,
  signOutSession,
} from '@/services/authSession';
import { getAuthMode } from '@/services/cognitoConfig';
import * as healthHook from '@/hooks/useApiHealth';

vi.mock('@/hooks/useApiHealth', () => ({
  useApiHealth: vi.fn(),
}));

function makeFakeJwt(expSecondsFromNow: number): string {
  const encodePart = (obj: Record<string, unknown>) =>
    btoa(JSON.stringify(obj)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const header = encodePart({ alg: 'HS256', typ: 'JWT' });
  const payload = encodePart({
    sub: 'user-local-1',
    exp: Math.floor(Date.now() / 1000) + expSecondsFromNow,
  });
  return `${header}.${payload}.signature`;
}

describe('Local email/password JWT frontend auth integration', () => {
  beforeEach(() => {
    clearLocalSession();
    window.sessionStorage.clear();
    window.localStorage.clear();
    vi.clearAllMocks();
    vi.stubEnv('VITE_COGNITO_USER_POOL_ID', '');
    vi.stubEnv('VITE_COGNITO_USER_POOL_CLIENT_ID', '');
    vi.stubEnv('VITE_ENABLE_DEV_AUTH', 'false');
    vi.stubEnv('VITE_AUTH_MODE', 'local');
    vi.mocked(healthHook.useApiHealth).mockReturnValue({
      health: {
        status: 'healthy',
        service: 'Andaaz Se API',
        environment: 'production',
        aws_mode: 'local-jwt-auth',
      },
      loading: false,
      error: null,
    });
  });

  afterEach(() => {
    clearLocalSession();
    vi.unstubAllEnvs();
    vi.restoreAllMocks();
  });

  it('activates local auth mode, registers an account, and attaches Bearer JWT', async () => {
    expect(getAuthMode()).toBe('local');
    const token = makeFakeJwt(3600);

    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            access_token: token,
            token_type: 'bearer',
            expires_in: 3600,
            auth_mode: 'local',
            user: {
              user_id: 'user-local-1',
              name: 'Priya Mehta',
              email: 'priya@example.com',
              preferred_language: 'Hinglish',
              created_at: '2026-12-18T00:00:00Z',
              updated_at: '2026-12-18T00:00:00Z',
            },
          }),
          { status: 201, headers: { 'Content-Type': 'application/json' } }
        )
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify([]), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      );

    render(
      <MemoryRouter initialEntries={['/login?family=fam-9&token=tok-abc']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<ProtectedRoute />}>
            <Route path="/join" element={<div>Join Family Reached</div>} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText('Email & Password Sign-In')).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getAllByRole('button', { name: 'Create Account' })[0]);
    await user.type(screen.getByLabelText('Full name'), 'Priya Mehta');
    await user.type(screen.getByLabelText('Email address'), 'priya@example.com');
    await user.type(screen.getByLabelText('Password'), 'StrongPassword!123');
    await user.click(screen.getAllByRole('button', { name: 'Create Account' })[1]);

    await waitFor(() => {
      expect(screen.getByText('Join Family Reached')).toBeInTheDocument();
    });
    expect(hasActiveLocalSession()).toBe(true);

    await apiClient.get('/families');
    expect(fetchMock).toHaveBeenLastCalledWith(
      expect.stringMatching(/\/families$/),
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: `Bearer ${token}`,
        }),
      })
    );
  });

  it('logs in, updates password on ProfileSettingsPage, and clears expired or 401 tokens', async () => {
    const initialToken = makeFakeJwt(3600);
    const rotatedToken = makeFakeJwt(3600);

    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/auth/login')) {
        return new Response(
          JSON.stringify({
            access_token: initialToken,
            token_type: 'bearer',
            expires_in: 3600,
            auth_mode: 'local',
            user: {
              user_id: 'user-local-1',
              name: 'Priya Mehta',
              email: 'priya@example.com',
              preferred_language: 'Hinglish',
              created_at: '2026-12-18T00:00:00Z',
              updated_at: '2026-12-18T00:00:00Z',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }
      if (url.endsWith('/auth/me')) {
        return new Response(
          JSON.stringify({
            auth_mode: 'local',
            user: {
              user_id: 'user-local-1',
              name: 'Priya Mehta',
              email: 'priya@example.com',
              preferred_language: 'Hinglish',
              created_at: '2026-12-18T00:00:00Z',
              updated_at: '2026-12-18T00:00:00Z',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }
      if (url.endsWith('/families')) {
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/auth/change-password')) {
        return new Response(
          JSON.stringify({
            access_token: rotatedToken,
            token_type: 'bearer',
            expires_in: 3600,
            auth_mode: 'local',
            user: {
              user_id: 'user-local-1',
              name: 'Priya Mehta',
              email: 'priya@example.com',
              preferred_language: 'Hinglish',
              created_at: '2026-12-18T00:00:00Z',
              updated_at: '2026-12-18T00:00:00Z',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }
      return new Response(JSON.stringify({ detail: 'Invalid token' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      });
    });

    render(
      <MemoryRouter initialEntries={['/login']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<ProtectedRoute />}>
            <Route path="/" element={<ProfileSettingsPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Email address'), 'priya@example.com');
    await user.type(screen.getByLabelText('Password'), 'StrongPassword!123');
    await user.click(screen.getAllByRole('button', { name: 'Sign In' })[1]);

    await waitFor(() => {
      expect(screen.getByText('Email & Password Session:')).toBeInTheDocument();
    });

    await user.type(screen.getByLabelText('Current password'), 'StrongPassword!123');
    await user.type(screen.getByLabelText('New password'), 'UpdatedPassword!456');
    await user.click(screen.getByRole('button', { name: 'Update Password' }));

    await waitFor(() => {
      expect(
        screen.getByText('Password updated and your session token has been refreshed.')
      ).toBeInTheDocument();
    });

    // A 401 response clears the stored local session cleanly
    await expect(apiClient.get('/recipes')).rejects.toMatchObject({ status: 401 });
    expect(hasActiveLocalSession()).toBe(false);

    // Expired token stored in sessionStorage is rejected by ProtectedRoute
    window.sessionStorage.setItem('andaaz_se_local_access_token', makeFakeJwt(-60));
    expect(hasActiveLocalSession()).toBe(false);
    expect(fetchMock).toHaveBeenCalled();

    await signOutSession();
  });
});
