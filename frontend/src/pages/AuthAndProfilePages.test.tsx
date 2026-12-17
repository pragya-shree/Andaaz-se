import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ProtectedRoute } from '@/components/ProtectedRoute';
import { LoginPage } from '@/pages/LoginPage';
import { ProfileSettingsPage } from '@/pages/ProfileSettingsPage';
import { ApiError } from '@/services/api';
import * as devAuth from '@/services/devAuth';
import * as familyService from '@/services/familyService';
import * as userService from '@/services/userService';
import * as healthHook from '@/hooks/useApiHealth';
import {
  ApiFamily,
  ApiFamilyMemberDetail,
  ApiFamilyMembership,
  DevBootstrapResponse,
} from '@/types/api';

vi.mock('@/services/familyService', () => ({
  listFamilies: vi.fn(),
  getMyMembership: vi.fn(),
  listFamilyMembers: vi.fn(),
}));

vi.mock('@/services/userService', () => ({
  getMyProfile: vi.fn(),
  updateMyProfile: vi.fn(),
}));

vi.mock('@/hooks/useApiHealth', () => ({
  useApiHealth: vi.fn(),
}));

const MOCK_BOOT: DevBootstrapResponse = {
  user: {
    user_id: 'user-dadi-1',
    name: 'Kamla Mehta (Dadi)',
    email: 'kamla.mehta@example.com',
    preferred_language: 'Hindi',
    created_at: '2026-12-17T00:00:00Z',
    updated_at: '2026-12-17T00:00:00Z',
  },
  families: [
    {
      family_id: 'fam-1',
      family_name: 'Mehta Parivaar Kitchen',
      require_owner_approval: true,
      owner_id: 'user-dadi-1',
      created_at: '2026-12-17T00:00:00Z',
    },
  ],
  auth_mode: 'development-header',
  dev_auth_header: 'X-Dev-User-Id',
};

const MOCK_FAMILY: ApiFamily = MOCK_BOOT.families[0];
const MOCK_MEMBERSHIP: ApiFamilyMembership = {
  membership_id: 'mem-1',
  family_id: 'fam-1',
  user_id: 'user-dadi-1',
  role: 'OWNER',
  relation: 'Grandmother',
  joined_at: '2026-12-17T00:00:00Z',
};
const MOCK_MEMBERS: ApiFamilyMemberDetail[] = [
  {
    ...MOCK_MEMBERSHIP,
    user_name: 'Kamla Mehta (Dadi)',
    user_email: 'kamla.mehta@example.com',
  },
];

describe('LoginPage, ProfileSettingsPage, and ProtectedRoute', () => {
  beforeEach(() => {
    devAuth.clearDevSession();
    window.localStorage.clear();
    vi.restoreAllMocks();
    vi.mocked(userService.getMyProfile).mockResolvedValue({
      user: MOCK_BOOT.user,
      auth_mode: 'development',
    });
    vi.mocked(healthHook.useApiHealth).mockReturnValue({
      health: {
        status: 'healthy',
        service: 'Andaaz Se API',
        environment: 'development',
        aws_mode: 'local-foundation',
      },
      loading: false,
      error: null,
    });
  });

  it('LoginPage calls dev-bootstrap, establishes session, and handles backend error', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValueOnce(new TypeError('Network down'))
      .mockResolvedValueOnce(
        new Response(JSON.stringify(MOCK_BOOT), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      );

    render(
      <MemoryRouter initialEntries={['/login']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/" element={<div>Dashboard Reached</div>} />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText(/Development-Only Sign-In:/i)).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(
      screen.getByRole('button', { name: 'Sign In with Development User' })
    );

    expect(
      await screen.findByText(/Unable to reach the Andaaz Se backend server/i)
    ).toBeInTheDocument();
    expect(devAuth.hasActiveDevSession()).toBe(false);

    await user.click(
      screen.getByRole('button', { name: 'Sign In with Development User' })
    );

    expect(await screen.findByText('Dashboard Reached')).toBeInTheDocument();
    expect(devAuth.getActiveDevUserId()).toBe('user-dadi-1');
    expect(devAuth.getAuthHeaders()).toEqual({ 'X-Dev-User-Id': 'user-dadi-1' });
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });

  it('ProtectedRoute redirects unauthenticated users to /login and preserves session on refresh', async () => {
    vi.mocked(familyService.listFamilies).mockResolvedValue([MOCK_FAMILY]);
    vi.mocked(familyService.getMyMembership).mockResolvedValue(MOCK_MEMBERSHIP);
    vi.mocked(familyService.listFamilyMembers).mockResolvedValue(MOCK_MEMBERS);

    const { unmount } = render(
      <MemoryRouter initialEntries={['/profile']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<ProtectedRoute />}>
            <Route path="/profile" element={<ProfileSettingsPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect(
      await screen.findByRole('button', { name: 'Sign In with Development User' })
    ).toBeInTheDocument();
    expect(familyService.listFamilies).not.toHaveBeenCalled();
    unmount();

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify(MOCK_BOOT), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    );
    devAuth.setActiveDevUserId('user-dadi-1');

    render(
      <MemoryRouter initialEntries={['/profile']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<ProtectedRoute />}>
            <Route path="/profile" element={<ProfileSettingsPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect(
      await screen.findByRole('heading', { name: 'Kamla Mehta (Dadi)' })
    ).toBeInTheDocument();
    expect(screen.getByText('Mehta Parivaar Kitchen')).toBeInTheDocument();
  });

  it('ProfileSettingsPage validates, persists profile updates via PATCH /users/me, and handles API errors', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify(MOCK_BOOT), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    );
    devAuth.setActiveDevUserId('user-dadi-1');

    vi.mocked(familyService.listFamilies).mockResolvedValue([MOCK_FAMILY]);
    vi.mocked(familyService.getMyMembership).mockResolvedValue(MOCK_MEMBERSHIP);
    vi.mocked(familyService.listFamilyMembers).mockResolvedValue(MOCK_MEMBERS);
    vi.mocked(userService.updateMyProfile)
      .mockRejectedValueOnce(new ApiError('Backend validation failed', 422))
      .mockResolvedValueOnce({
        ...MOCK_BOOT.user,
        name: 'Kamla Devi Mehta',
        preferred_language: 'English',
      });

    render(
      <MemoryRouter initialEntries={['/profile']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<ProtectedRoute />}>
            <Route path="/profile" element={<ProfileSettingsPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    const nameInput = await screen.findByLabelText('Display name');
    expect(nameInput).toHaveValue('Kamla Mehta (Dadi)');

    const user = userEvent.setup();

    // Client-side validation rejects too-short name without calling backend
    await user.clear(nameInput);
    await user.type(nameInput, 'K');
    await user.click(screen.getByRole('button', { name: 'Save Profile' }));
    expect(
      await screen.findByText('Display name must be at least 2 characters.')
    ).toBeInTheDocument();
    expect(userService.updateMyProfile).not.toHaveBeenCalled();

    // Valid edit + language toggle surfaces backend error cleanly
    await user.clear(nameInput);
    await user.type(nameInput, 'Kamla Devi Mehta');
    await user.click(screen.getByRole('button', { name: 'English' }));
    await user.click(screen.getByRole('button', { name: 'Save Profile' }));

    expect(await screen.findByText('Backend validation failed')).toBeInTheDocument();

    // Retry succeeds and updates displayed user identity
    await user.click(screen.getByRole('button', { name: 'Save Profile' }));
    await waitFor(() => {
      expect(userService.updateMyProfile).toHaveBeenLastCalledWith({
        name: 'Kamla Devi Mehta',
        preferred_language: 'English',
      });
    });
    expect(
      await screen.findByText('Profile updated for "Kamla Devi Mehta" (English).')
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Kamla Devi Mehta' })
    ).toBeInTheDocument();

    // Local display preferences remain browser-only
    await user.click(screen.getByRole('button', { name: 'Save Local Preferences' }));
    expect(
      await screen.findByText(/Saved display preferences locally in this browser/i)
    ).toBeInTheDocument();

    // Sign Out clears session and routes to /login
    await user.click(screen.getByRole('button', { name: 'Sign Out' }));
    await waitFor(() => {
      expect(devAuth.hasActiveDevSession()).toBe(false);
    });
    expect(
      await screen.findByRole('button', { name: 'Sign In with Development User' })
    ).toBeInTheDocument();
  });

  it('ProfileSettingsPage surfaces error when backend session fails with 401', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify(MOCK_BOOT), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    );
    devAuth.setActiveDevUserId('user-dadi-1');
    vi.mocked(userService.getMyProfile).mockRejectedValueOnce(
      new ApiError('Authenticated user could not be verified.', 401)
    );

    render(
      <MemoryRouter initialEntries={['/profile']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<ProtectedRoute />}>
            <Route path="/profile" element={<ProfileSettingsPage />} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect(
      await screen.findByText(
        'Your development session is missing or expired. Please sign in again.'
      )
    ).toBeInTheDocument();
    expect(devAuth.hasActiveDevSession()).toBe(false);
  });
});
