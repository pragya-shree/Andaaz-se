import { MemoryRouter } from 'react-router-dom';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { FamilyCirclePage } from '@/pages/FamilyCirclePage';
import { ApiError } from '@/services/api';
import * as devAuth from '@/services/devAuth';
import * as familyService from '@/services/familyService';
import {
  ApiFamily,
  ApiFamilyMemberDetail,
  ApiFamilyMembership,
  ApiInvitation,
  ApiInvitationCreated,
  DevBootstrapResponse,
} from '@/types/api';

vi.mock('@/services/devAuth', async () => {
  const actual = await vi.importActual<typeof import('@/services/devAuth')>(
    '@/services/devAuth'
  );
  return {
    ...actual,
    bootstrapDevSession: vi.fn(),
    withDevSession: vi.fn(
      async <T,>(
        action: (session: {
          user: DevBootstrapResponse['user'];
          families: DevBootstrapResponse['families'];
        }) => Promise<T>
      ) => action({ user: MOCK_BOOT.user, families: MOCK_BOOT.families })
    ),
  };
});

vi.mock('@/services/familyService', () => ({
  listFamilies: vi.fn(),
  createFamily: vi.fn(),
  getFamily: vi.fn(),
  updateFamily: vi.fn(),
  listFamilyMembers: vi.fn(),
  getMyMembership: vi.fn(),
  createInvitation: vi.fn(),
  listInvitations: vi.fn(),
  validateInvitation: vi.fn(),
  approveInvitation: vi.fn(),
  acceptInvitation: vi.fn(),
  revokeInvitation: vi.fn(),
}));

const MOCK_BOOT: DevBootstrapResponse = {
  user: {
    user_id: 'user-owner-1',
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

const MOCK_API_FAMILY: ApiFamily = {
  family_id: 'fam-1',
  family_name: 'Mehta Parivaar Kitchen',
  require_owner_approval: true,
  owner_id: 'user-owner-1',
  created_at: '2026-12-17T00:00:00Z',
};

const MOCK_MEMBERS: ApiFamilyMemberDetail[] = [
  {
    membership_id: 'mem-1',
    family_id: 'fam-1',
    user_id: 'user-owner-1',
    role: 'OWNER',
    relation: 'Grandmother',
    joined_at: '2026-12-17T00:00:00Z',
    user_name: 'Kamla Mehta (Dadi)',
    user_email: 'kamla.mehta@example.com',
  },
];

const MOCK_MEMBERSHIP: ApiFamilyMembership = {
  membership_id: 'mem-1',
  family_id: 'fam-1',
  user_id: 'user-owner-1',
  role: 'OWNER',
  relation: 'Grandmother',
  joined_at: '2026-12-17T00:00:00Z',
};

const PENDING_INVITE: ApiInvitation = {
  invitation_id: 'inv-12345678',
  family_id: 'fam-1',
  expires_at: '2026-12-24T00:00:00Z',
  max_uses: 1,
  uses_count: 0,
  status: 'PENDING',
  created_by: 'user-owner-1',
  created_at: '2026-12-17T00:00:00Z',
};

function renderFamilyCircle() {
  return render(
    <MemoryRouter>
      <FamilyCirclePage />
    </MemoryRouter>
  );
}

describe('FamilyCirclePage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(devAuth.bootstrapDevSession).mockResolvedValue(MOCK_BOOT);
  });

  it('shows error state and retries when backend loading fails', async () => {
    vi.mocked(familyService.listFamilies)
      .mockRejectedValueOnce(new ApiError('Backend offline', 0))
      .mockResolvedValueOnce([]);

    renderFamilyCircle();

    expect(await screen.findByText('Could not load Family Circle')).toBeInTheDocument();
    expect(screen.getByText('Backend offline')).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Try Again' }));

    expect(
      await screen.findByText('Create your first Family Circle')
    ).toBeInTheDocument();
  });

  it('loads real family data and supports creating, approving, revoking, and toggling approval', async () => {
    vi.mocked(familyService.listFamilies).mockResolvedValue([MOCK_API_FAMILY]);
    vi.mocked(familyService.listFamilyMembers).mockResolvedValue(MOCK_MEMBERS);
    vi.mocked(familyService.getMyMembership).mockResolvedValue(MOCK_MEMBERSHIP);
    vi.mocked(familyService.listInvitations).mockResolvedValue([PENDING_INVITE]);

    const createdSecret: ApiInvitationCreated = {
      invitation_id: 'inv-new-9999',
      family_id: 'fam-1',
      expires_at: '2026-12-24T00:00:00Z',
      max_uses: 1,
      uses_count: 0,
      status: 'PENDING',
      created_by: 'user-owner-1',
      created_at: '2026-12-17T01:00:00Z',
      invitation_code: 'ABCD-2345',
      invitation_token: 'secret-url-token',
    };
    vi.mocked(familyService.createInvitation).mockResolvedValue(createdSecret);
    vi.mocked(familyService.approveInvitation).mockResolvedValue({
      ...PENDING_INVITE,
      status: 'APPROVED',
    });
    vi.mocked(familyService.revokeInvitation).mockResolvedValue({
      ...PENDING_INVITE,
      status: 'REVOKED',
    });
    vi.mocked(familyService.updateFamily).mockResolvedValue({
      ...MOCK_API_FAMILY,
      require_owner_approval: false,
    });

    renderFamilyCircle();

    expect(await screen.findByText('Mehta Parivaar Kitchen')).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Kamla Mehta (Dadi)' })
    ).toBeInTheDocument();
    expect(screen.getByText('PENDING')).toBeInTheDocument();

    const user = userEvent.setup();

    // Generate invitation reveals raw code once
    await user.click(screen.getByRole('button', { name: 'Generate Invitation' }));
    expect(await screen.findByText('ABCD-2345')).toBeInTheDocument();

    // Approve invitation
    const approveButtons = screen.getAllByRole('button', { name: 'Approve' });
    await user.click(approveButtons[approveButtons.length - 1]);
    await waitFor(() => {
      expect(familyService.approveInvitation).toHaveBeenCalledWith('fam-1', 'inv-12345678');
    });
    expect(await screen.findByText('APPROVED')).toBeInTheDocument();

    // Revoke invitation
    const revokeButtons = screen.getAllByRole('button', { name: 'Revoke' });
    await user.click(revokeButtons[revokeButtons.length - 1]);
    await waitFor(() => {
      expect(familyService.revokeInvitation).toHaveBeenCalledWith('fam-1', 'inv-12345678');
    });
    expect(await screen.findByText('REVOKED')).toBeInTheDocument();

    // Toggle owner approval setting
    const approvalSwitch = screen.getByRole('switch', {
      name: 'Require Owner approval before joining',
    });
    await user.click(approvalSwitch);
    await waitFor(() => {
      expect(familyService.updateFamily).toHaveBeenCalledWith('fam-1', {
        require_owner_approval: false,
      });
    });
  });

  it('displays action error feedback if invitation approval fails', async () => {
    vi.mocked(familyService.listFamilies).mockResolvedValue([MOCK_API_FAMILY]);
    vi.mocked(familyService.listFamilyMembers).mockResolvedValue(MOCK_MEMBERS);
    vi.mocked(familyService.getMyMembership).mockResolvedValue(MOCK_MEMBERSHIP);
    vi.mocked(familyService.listInvitations).mockResolvedValue([PENDING_INVITE]);
    vi.mocked(familyService.approveInvitation).mockRejectedValue(
      new ApiError('Expired invitations cannot be approved.', 400)
    );

    renderFamilyCircle();
    await screen.findByText('Mehta Parivaar Kitchen');

    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Approve' }));

    expect(
      await screen.findByText('Expired invitations cannot be approved.')
    ).toBeInTheDocument();
  });
});
