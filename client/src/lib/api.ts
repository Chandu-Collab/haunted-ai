// One place for every call to the backend (the FastAPI server in /backend).
//
// - Reads the server address from VITE_API_BASE_URL (falls back to localhost:8000 in dev).
// - Adds the login token to every request when the user is signed in.
// - Turns the server's {"error": "..."} replies into an ApiError with that message.
// - If the server rejects a saved token (expired, or issued by another server),
//   signs the user out instead of leaving them stuck in a half-logged-in state.

const DEV_FALLBACK_URL = 'http://localhost:8000';

export const API_BASE_URL: string = (
  import.meta.env.VITE_API_BASE_URL || (import.meta.env.DEV ? DEV_FALLBACK_URL : '')
).replace(/\/+$/, '');

const TOKEN_KEYS = ['jwt', 'authToken'];
const USER_KEY = 'haunted_user';
export const AUTH_EXPIRED_EVENT = 'haunted:auth-expired';

export function getToken(): string | null {
  try {
    for (const key of TOKEN_KEYS) {
      const value = localStorage.getItem(key);
      if (value) return value;
    }
  } catch {
    /* storage unavailable */
  }
  return null;
}

export function clearSession(): void {
  try {
    [...TOKEN_KEYS, USER_KEY].forEach(key => localStorage.removeItem(key));
  } catch {
    /* storage unavailable */
  }
  window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
}

export class ApiError extends Error {
  status: number;
  details?: unknown;

  constructor(message: string, status: number, details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.details = details;
  }
}

type Query = Record<string, string | number | boolean | null | undefined>;

export interface ApiOptions {
  method?: string;
  /** Sent as JSON, or as-is when it is FormData. */
  body?: unknown;
  query?: Query;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

export function apiUrl(path: string, query?: Query): string {
  const url = `${API_BASE_URL}${path.startsWith('/') ? path : `/${path}`}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== '') params.append(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

/** Files the server hosts (like /uploads/...) are returned as paths; make them loadable. */
export function assetUrl(url: string | null | undefined): string {
  if (!url) return '';
  if (/^(https?:|data:|blob:)/.test(url)) return url;
  return `${API_BASE_URL}${url.startsWith('/') ? url : `/${url}`}`;
}

async function readError(response: Response): Promise<ApiError> {
  let message = response.statusText || `Request failed (${response.status})`;
  let details: unknown;
  try {
    const data = await response.json();
    if (data && typeof data.error === 'string') message = data.error;
    details = data?.details;
    // Validation errors: show the first problem instead of a bare "Invalid request".
    const first = Array.isArray(details) ? details[0] : undefined;
    if (first?.message) message = first.field ? `${first.field}: ${first.message}` : first.message;
  } catch {
    /* not JSON */
  }
  return new ApiError(message, response.status, details);
}

/** Low-level request: returns the Response when it is OK, throws ApiError otherwise. */
export async function apiRequest(path: string, options: ApiOptions = {}): Promise<Response> {
  const { method = 'GET', body, query, headers = {}, signal } = options;
  const token = getToken();
  const isForm = typeof FormData !== 'undefined' && body instanceof FormData;

  const send = (withToken: boolean) =>
    fetch(apiUrl(path, query), {
      method,
      signal,
      headers: {
        Accept: 'application/json',
        ...(body !== undefined && !isForm ? { 'Content-Type': 'application/json' } : {}),
        ...(withToken && token ? { Authorization: `Bearer ${token}` } : {}),
        ...headers,
      },
      body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
    });

  let response: Response;
  try {
    response = await send(true);
  } catch (error) {
    if ((error as Error)?.name === 'AbortError') throw error;
    throw new ApiError("Can't reach the server. Check your connection and try again.", 0);
  }

  if (response.status === 401 && token) {
    // The saved token is no longer valid here: sign out, then retry once as a guest
    // (endpoints that need an account will still answer 401 and the caller shows it).
    clearSession();
    response = await send(false);
  }

  if (!response.ok) throw await readError(response);
  return response;
}

/** Request that returns parsed JSON. */
export async function apiFetch<T = any>(path: string, options: ApiOptions = {}): Promise<T> {
  const response = await apiRequest(path, options);
  if (response.status === 204) return undefined as T;
  const text = await response.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

export const api = {
  get: <T = any>(path: string, query?: Query, options?: ApiOptions) =>
    apiFetch<T>(path, { ...options, query }),
  post: <T = any>(path: string, body?: unknown, options?: ApiOptions) =>
    apiFetch<T>(path, { ...options, method: 'POST', body }),
  put: <T = any>(path: string, body?: unknown, options?: ApiOptions) =>
    apiFetch<T>(path, { ...options, method: 'PUT', body }),
  patch: <T = any>(path: string, body?: unknown, options?: ApiOptions) =>
    apiFetch<T>(path, { ...options, method: 'PATCH', body }),
  delete: <T = any>(path: string, options?: ApiOptions) =>
    apiFetch<T>(path, { ...options, method: 'DELETE' }),
};

/** Downloads a server response (for example a chat export) as a file. */
export async function downloadFile(path: string, query: Query, filename: string): Promise<void> {
  const response = await apiRequest(path, { query, headers: { Accept: '*/*' } });
  const blob = await response.blob();
  const href = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = href;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(href);
}

export interface ChatStreamDone {
  message: { id: string; content: string; isGhost: boolean; timestamp?: string; [key: string]: any };
  analysis: Record<string, any>;
}

/**
 * Sends a chat message and streams the ghost's reply (Server-Sent Events from
 * POST /api/chat/send/stream). Calls onToken with each piece of text as it arrives
 * and resolves with the saved message once the reply is complete.
 */
export async function streamChat(
  body: Record<string, unknown>,
  onToken: (text: string) => void,
  signal?: AbortSignal,
): Promise<ChatStreamDone> {
  const response = await apiRequest('/api/chat/send/stream', {
    method: 'POST',
    body,
    signal,
    headers: { Accept: 'text/event-stream' },
  });
  if (!response.body) throw new ApiError('Streaming is not supported by this browser', 502);

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let done: ChatStreamDone | null = null;

  const handleEvent = (raw: string) => {
    let event = 'message';
    const data: string[] = [];
    for (const line of raw.split('\n')) {
      if (line.startsWith('event:')) event = line.slice(6).trim();
      else if (line.startsWith('data:')) data.push(line.slice(5).trimStart());
    }
    if (!data.length) return;
    const payload = JSON.parse(data.join('\n'));
    if (event === 'token' && typeof payload.text === 'string') onToken(payload.text);
    else if (event === 'done') done = payload as ChatStreamDone;
    else if (event === 'error') throw new ApiError(payload.error || 'The ghost lost its voice', 500);
  };

  for (;;) {
    const { value, done: finished } = await reader.read();
    if (value) buffer += decoder.decode(value, { stream: true });
    buffer = buffer.replace(/\r\n/g, '\n');
    let boundary: number;
    while ((boundary = buffer.indexOf('\n\n')) !== -1) {
      handleEvent(buffer.slice(0, boundary));
      buffer = buffer.slice(boundary + 2);
    }
    if (finished) break;
  }
  if (buffer.trim()) handleEvent(buffer);
  if (!done) throw new ApiError('The reply was cut off. Please try again.', 502);
  return done;
}
