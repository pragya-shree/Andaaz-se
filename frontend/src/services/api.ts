import { clearLocalSession, getSessionAuthHeaders } from '@/services/authSession';
import { getAuthMode } from '@/services/cognitoConfig';

const DEFAULT_API_BASE_URL = 'http://localhost:8000/api/v1';

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL;
  return (configured && configured.trim() ? configured.trim() : DEFAULT_API_BASE_URL).replace(
    /\/+$/,
    ''
  );
}

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(message: string, status: number, detail?: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail ?? message;
  }
}

export interface ApiRequestOptions {
  headers?: Record<string, string>;
  includeAuth?: boolean;
  signal?: AbortSignal;
}

interface ValidationErrorItem {
  loc?: Array<string | number>;
  msg?: string;
}

function extractErrorDetail(payload: unknown, fallbackStatus: number): string {
  if (payload && typeof payload === 'object' && 'detail' in payload) {
    const detail = (payload as { detail: unknown }).detail;
    if (typeof detail === 'string' && detail.trim()) {
      return detail;
    }
    if (Array.isArray(detail) && detail.length > 0) {
      const messages = detail
        .map((entry) => {
          if (entry && typeof entry === 'object') {
            const item = entry as ValidationErrorItem;
            return item.msg ?? null;
          }
          return null;
        })
        .filter((msg): msg is string => Boolean(msg));
      if (messages.length > 0) {
        return messages.join('; ');
      }
    }
  }
  return `Request failed with status ${fallbackStatus}.`;
}

async function parseJsonSafe(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) {
    return null;
  }
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return null;
  }
}

export async function apiRequest<T>(
  method: 'GET' | 'POST' | 'PATCH' | 'DELETE',
  path: string,
  body?: unknown,
  options: ApiRequestOptions = {}
): Promise<T> {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const url = `${getApiBaseUrl()}${normalizedPath}`;

  const authHeaders = options.includeAuth !== false ? await getSessionAuthHeaders() : {};
  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...authHeaders,
    ...(options.headers ?? {}),
  };

  const isFormData = typeof FormData !== 'undefined' && body instanceof FormData;
  if (body !== undefined && !isFormData) {
    headers['Content-Type'] = 'application/json';
  }

  let response: Response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body:
        body === undefined
          ? undefined
          : isFormData
            ? body
            : JSON.stringify(body),
      signal: options.signal,
    });
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    throw new ApiError(
      'Unable to reach the Andaaz Se backend server. Check that the API is running and reachable.',
      0
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const parsed = await parseJsonSafe(response);

  if (!response.ok) {
    if (response.status === 401 && options.includeAuth !== false && getAuthMode() === 'local') {
      clearLocalSession();
    }
    const detail = extractErrorDetail(parsed, response.status);
    throw new ApiError(detail, response.status, detail);
  }

  return parsed as T;
}

export const apiClient = {
  get: <T>(path: string, options?: ApiRequestOptions): Promise<T> =>
    apiRequest<T>('GET', path, undefined, options),
  post: <T>(path: string, body?: unknown, options?: ApiRequestOptions): Promise<T> =>
    apiRequest<T>('POST', path, body, options),
  patch: <T>(path: string, body?: unknown, options?: ApiRequestOptions): Promise<T> =>
    apiRequest<T>('PATCH', path, body, options),
  delete: <T = void>(path: string, options?: ApiRequestOptions): Promise<T> =>
    apiRequest<T>('DELETE', path, undefined, options),
};

export interface HealthResponse {
  status: string;
  service: string;
  environment: string;
  aws_mode: string;
  ai_extraction_enabled?: boolean;
  ai_provider?: 'gemini' | 'aws' | null;
}

export async function fetchApiHealth(): Promise<HealthResponse> {
  return apiClient.get<HealthResponse>('/health', { includeAuth: false });
}
