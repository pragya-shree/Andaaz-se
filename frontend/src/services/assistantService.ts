import { apiClient, ApiRequestOptions } from '@/services/api';
import { AskDadiRequest, AskDadiResponse } from '@/types/api';

export function askDadiQuestion(
  payload: AskDadiRequest,
  options?: ApiRequestOptions
): Promise<AskDadiResponse> {
  return apiClient.post<AskDadiResponse>('/assistant/ask', payload, options);
}
