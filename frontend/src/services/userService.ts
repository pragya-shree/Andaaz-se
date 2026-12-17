import { apiClient } from '@/services/api';
import { updateCachedDevUser } from '@/services/devAuth';
import { ApiUser, ApiUserUpdatePayload, AuthMeResponse } from '@/types/api';

export function getMyProfile(): Promise<AuthMeResponse> {
  return apiClient.get<AuthMeResponse>('/auth/me');
}

export async function updateMyProfile(
  payload: ApiUserUpdatePayload
): Promise<ApiUser> {
  const updated = await apiClient.patch<ApiUser>('/users/me', payload);
  updateCachedDevUser(updated);
  return updated;
}
