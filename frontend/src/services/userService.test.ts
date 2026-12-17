import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '@/services/api';
import { clearDevSession, getCachedDevSession, setActiveDevUserId } from '@/services/devAuth';
import { getMyProfile, updateMyProfile } from '@/services/userService';

describe('userService', () => {
  beforeEach(() => {
    clearDevSession();
    vi.restoreAllMocks();
  });

  it('calls GET /auth/me and PATCH /users/me via apiClient', async () => {
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValueOnce({
      user: {
        user_id: 'u-1',
        name: 'Kamla Mehta (Dadi)',
        email: 'kamla.mehta@example.com',
        preferred_language: 'Hindi',
        created_at: '2026-12-17T00:00:00Z',
        updated_at: '2026-12-17T00:00:00Z',
      },
      auth_mode: 'development',
    });

    const updatedUser = {
      user_id: 'u-1',
      name: 'Kamla Devi Mehta',
      email: 'kamla.mehta@example.com',
      preferred_language: 'English',
      created_at: '2026-12-17T00:00:00Z',
      updated_at: '2026-12-17T01:00:00Z',
    };
    const patchSpy = vi.spyOn(apiClient, 'patch').mockResolvedValueOnce(updatedUser);

    setActiveDevUserId('u-1');
    const me = await getMyProfile();
    expect(me.user.name).toBe('Kamla Mehta (Dadi)');
    expect(getSpy).toHaveBeenCalledWith('/auth/me');

    const res = await updateMyProfile({
      name: 'Kamla Devi Mehta',
      preferred_language: 'English',
    });
    expect(res.name).toBe('Kamla Devi Mehta');
    expect(patchSpy).toHaveBeenCalledWith('/users/me', {
      name: 'Kamla Devi Mehta',
      preferred_language: 'English',
    });
    expect(getCachedDevSession()).toBeNull();
  });
});
