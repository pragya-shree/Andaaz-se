import { apiClient } from '@/services/api';
import {
  ApiFamily,
  ApiFamilyMemberDetail,
  ApiFamilyMembership,
  ApiInvitation,
  ApiInvitationCreated,
  ApiInvitationValidateResponse,
} from '@/types/api';

export interface CreateFamilyPayload {
  family_name: string;
  require_owner_approval?: boolean;
}

export interface UpdateFamilyPayload {
  family_name?: string;
  require_owner_approval?: boolean;
}

export interface CreateInvitationPayload {
  expires_in_days?: number;
  max_uses?: number;
}

export interface ValidateInvitationPayload {
  code?: string;
  token?: string;
}

export interface AcceptInvitationPayload {
  code?: string;
  token?: string;
  relation?: string;
}

export function listFamilies(): Promise<ApiFamily[]> {
  return apiClient.get<ApiFamily[]>('/families');
}

export function createFamily(payload: CreateFamilyPayload): Promise<ApiFamily> {
  return apiClient.post<ApiFamily>('/families', payload);
}

export function getFamily(familyId: string): Promise<ApiFamily> {
  return apiClient.get<ApiFamily>(`/families/${encodeURIComponent(familyId)}`);
}

export function updateFamily(
  familyId: string,
  payload: UpdateFamilyPayload
): Promise<ApiFamily> {
  return apiClient.patch<ApiFamily>(`/families/${encodeURIComponent(familyId)}`, payload);
}

export function listFamilyMembers(familyId: string): Promise<ApiFamilyMemberDetail[]> {
  return apiClient.get<ApiFamilyMemberDetail[]>(
    `/families/${encodeURIComponent(familyId)}/members`
  );
}

export function getMyMembership(familyId: string): Promise<ApiFamilyMembership> {
  return apiClient.get<ApiFamilyMembership>(
    `/families/${encodeURIComponent(familyId)}/membership`
  );
}

export function createInvitation(
  familyId: string,
  payload: CreateInvitationPayload = {}
): Promise<ApiInvitationCreated> {
  return apiClient.post<ApiInvitationCreated>(
    `/families/${encodeURIComponent(familyId)}/invitations`,
    payload
  );
}

export function listInvitations(familyId: string): Promise<ApiInvitation[]> {
  return apiClient.get<ApiInvitation[]>(
    `/families/${encodeURIComponent(familyId)}/invitations`
  );
}

export function validateInvitation(
  familyId: string,
  payload: ValidateInvitationPayload
): Promise<ApiInvitationValidateResponse> {
  return apiClient.post<ApiInvitationValidateResponse>(
    `/families/${encodeURIComponent(familyId)}/invitations/validate`,
    payload
  );
}

export function validateInvitationBySecret(
  payload: ValidateInvitationPayload
): Promise<ApiInvitationValidateResponse> {
  return apiClient.post<ApiInvitationValidateResponse>('/invitations/validate', payload);
}

export function approveInvitation(
  familyId: string,
  invitationId: string
): Promise<ApiInvitation> {
  return apiClient.post<ApiInvitation>(
    `/families/${encodeURIComponent(familyId)}/invitations/${encodeURIComponent(
      invitationId
    )}/approve`
  );
}

export function acceptInvitation(
  familyId: string,
  payload: AcceptInvitationPayload
): Promise<ApiFamilyMembership> {
  return apiClient.post<ApiFamilyMembership>(
    `/families/${encodeURIComponent(familyId)}/invitations/accept`,
    payload
  );
}

export function acceptInvitationBySecret(
  payload: AcceptInvitationPayload
): Promise<ApiFamilyMembership> {
  return apiClient.post<ApiFamilyMembership>('/invitations/accept', payload);
}

export function revokeInvitation(
  familyId: string,
  invitationId: string
): Promise<ApiInvitation> {
  return apiClient.post<ApiInvitation>(
    `/families/${encodeURIComponent(familyId)}/invitations/${encodeURIComponent(
      invitationId
    )}/revoke`
  );
}
