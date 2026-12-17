import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { JoinFamilyPage } from '@/pages/JoinFamilyPage';
import { LoginPage } from '@/pages/LoginPage';
import * as devAuth from '@/services/devAuth';
import * as familyService from '@/services/familyService';
import { ApiFamilyMembership, ApiInvitationValidateResponse, DevBootstrapResponse } from '@/types/api';

vi.mock('@/services/devAuth', async () => {
  const actual = await vi.importActual<typeof import('@/services/devAuth')>(
    '@/services/devAuth'
  );
  return {
    ...actual,
    bootstrapDevSession: vi.fn(),
    withDevSession: vi.fn(),
  };
});

vi.mock('@/services/familyService', () => ({
  validateInvitation: vi.fn(),
  validateInvitationBySecret: vi.fn(),
  acceptInvitation: vi.fn(),
  acceptInvitationBySecret: vi.fn(),
}));

const MOCK_BOOT: DevBootstrapResponse = {
  user: {
    user_id: 'user-joiner-1',
    name: 'Ananya Mehta',
    email: 'ananya@example.com',
    preferred_language: 'Hinglish',
    created_at: '2026-12-17T00:00:00Z',
    updated_at: '2026-12-17T00:00:00Z',
  },
  families: [],
  auth_mode: 'development-header',
  dev_auth_header: 'X-Dev-User-Id',
};

describe('Invitation Onboarding Flow (LoginPage + JoinFamilyPage)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    devAuth.clearDevSession();
    vi.mocked(devAuth.bootstrapDevSession).mockResolvedValue(MOCK_BOOT);
    vi.mocked(devAuth.withDevSession).mockImplementation(async (action) =>
      action({ user: MOCK_BOOT.user, families: MOCK_BOOT.families })
    );
  });

  it('redirects through LoginPage with family/token link, checks pending owner approval, and joins once approved', async () => {
    const user = userEvent.setup();

    const pendingValidation: ApiInvitationValidateResponse = {
      valid: true,
      can_accept: false,
      invitation_id: 'inv-1',
      family_id: 'fam-1',
      family_name: 'Mehta Parivaar Kitchen',
      status: 'PENDING',
      requires_owner_approval: true,
      expires_at: '2026-12-24T00:00:00Z',
      remaining_uses: 1,
      reason: 'Invitation is awaiting family owner approval.',
    };
    const approvedValidation: ApiInvitationValidateResponse = {
      ...pendingValidation,
      can_accept: true,
      status: 'APPROVED',
      reason: null,
    };
    const createdMembership: ApiFamilyMembership = {
      membership_id: 'mem-new-1',
      family_id: 'fam-1',
      user_id: 'user-joiner-1',
      role: 'MEMBER',
      relation: 'Granddaughter',
      joined_at: '2026-12-17T00:00:00Z',
    };

    vi.mocked(familyService.validateInvitation)
      .mockResolvedValueOnce(pendingValidation)
      .mockResolvedValueOnce(approvedValidation);
    vi.mocked(familyService.acceptInvitation).mockResolvedValueOnce(createdMembership);

    render(
      <MemoryRouter initialEntries={['/login?family=fam-1&token=secret-tok-1']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/join" element={<JoinFamilyPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(
      screen.getByText(/invitation link detected\. sign in to continue/i)
    ).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /sign in with development user/i }));

    // Redirects to /join and automatically validates -> shows owner approval pending state
    expect(await screen.findByText('Awaiting Family Owner Approval')).toBeInTheDocument();
    expect(familyService.validateInvitation).toHaveBeenCalledWith('fam-1', {
      token: 'secret-tok-1',
    });

    // Owner approves -> user checks status again -> can now accept
    await user.click(screen.getByRole('button', { name: /check approval status/i }));

    const acceptBtn = await screen.findByRole('button', { name: /accept & join family/i });
    await user.type(screen.getByLabelText(/family relation/i), 'Granddaughter');
    await user.click(acceptBtn);

    expect(familyService.acceptInvitation).toHaveBeenCalledWith('fam-1', {
      token: 'secret-tok-1',
      relation: 'Granddaughter',
    });
    expect(
      await screen.findByText(/welcome to mehta parivaar kitchen!/i)
    ).toBeInTheDocument();
  });

  it('handles revoked or exhausted invitation codes via secret lookup cleanly', async () => {
    const user = userEvent.setup();
    vi.mocked(familyService.validateInvitationBySecret).mockResolvedValueOnce({
      valid: false,
      can_accept: false,
      invitation_id: 'inv-rev',
      family_id: 'fam-1',
      family_name: null,
      status: 'REVOKED',
      requires_owner_approval: true,
      expires_at: '2026-12-24T00:00:00Z',
      remaining_uses: 0,
      reason: 'Invitation has been revoked.',
    });

    render(
      <MemoryRouter initialEntries={['/join']}>
        <Routes>
          <Route path="/join" element={<JoinFamilyPage />} />
        </Routes>
      </MemoryRouter>
    );

    await user.type(screen.getByLabelText(/invitation code or link token/i), 'REV1-CODE');
    await user.click(screen.getByRole('button', { name: /verify invitation/i }));

    expect(await screen.findByText('Invitation has been revoked.')).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: /accept & join family/i })
    ).not.toBeInTheDocument();
  });
});
