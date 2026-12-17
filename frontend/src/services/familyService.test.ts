import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from '@/services/api';
import {
  acceptInvitation,
  approveInvitation,
  createFamily,
  createInvitation,
  getFamily,
  getMyMembership,
  listFamilies,
  listFamilyMembers,
  listInvitations,
  revokeInvitation,
  updateFamily,
  validateInvitation,
} from '@/services/familyService';

describe('familyService', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('calls exact backend endpoints for families and invitations', async () => {
    const getSpy = vi.spyOn(apiClient, 'get').mockResolvedValue({});
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValue({});
    const patchSpy = vi.spyOn(apiClient, 'patch').mockResolvedValue({});

    await listFamilies();
    await createFamily({ family_name: 'Mehta Kitchen', require_owner_approval: true });
    await getFamily('fam-1');
    await updateFamily('fam-1', { require_owner_approval: false });
    await listFamilyMembers('fam-1');
    await getMyMembership('fam-1');
    await createInvitation('fam-1', { expires_in_days: 7, max_uses: 2 });
    await listInvitations('fam-1');
    await validateInvitation('fam-1', { code: 'ABCD-1234' });
    await approveInvitation('fam-1', 'inv-1');
    await acceptInvitation('fam-1', { code: 'ABCD-1234', relation: 'Cousin' });
    await revokeInvitation('fam-1', 'inv-1');

    expect(getSpy).toHaveBeenNthCalledWith(1, '/families');
    expect(getSpy).toHaveBeenNthCalledWith(2, '/families/fam-1');
    expect(getSpy).toHaveBeenNthCalledWith(3, '/families/fam-1/members');
    expect(getSpy).toHaveBeenNthCalledWith(4, '/families/fam-1/membership');
    expect(getSpy).toHaveBeenNthCalledWith(5, '/families/fam-1/invitations');

    expect(postSpy).toHaveBeenNthCalledWith(1, '/families', {
      family_name: 'Mehta Kitchen',
      require_owner_approval: true,
    });
    expect(postSpy).toHaveBeenNthCalledWith(2, '/families/fam-1/invitations', {
      expires_in_days: 7,
      max_uses: 2,
    });
    expect(postSpy).toHaveBeenNthCalledWith(3, '/families/fam-1/invitations/validate', {
      code: 'ABCD-1234',
    });
    expect(postSpy).toHaveBeenNthCalledWith(
      4,
      '/families/fam-1/invitations/inv-1/approve'
    );
    expect(postSpy).toHaveBeenNthCalledWith(5, '/families/fam-1/invitations/accept', {
      code: 'ABCD-1234',
      relation: 'Cousin',
    });
    expect(postSpy).toHaveBeenNthCalledWith(
      6,
      '/families/fam-1/invitations/inv-1/revoke'
    );

    expect(patchSpy).toHaveBeenCalledWith('/families/fam-1', {
      require_owner_approval: false,
    });
  });
});
