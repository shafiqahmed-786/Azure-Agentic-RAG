import type { ApiError } from "./types";

export const API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const TOKEN_KEY = "ars_token";
const REFRESH_KEY = "ars_refresh";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function getRefreshToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(REFRESH_KEY);
}

export function setTokens(access: string, refresh: string): void {
  window.localStorage.setItem(TOKEN_KEY, access);
  window.localStorage.setItem(REFRESH_KEY, refresh);
}

export function clearTokens(): void {
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(REFRESH_KEY);
}

export class ApiRequestError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiRequestError";
  }
}

function parseError(body: unknown, fallback: string): string {
  if (body && typeof body === "object") {
    const err = body as ApiError;
    if (typeof err.detail === "string" && err.detail.length > 0) return err.detail;
  }
  return fallback;
}

async function refreshAccessToken(): Promise<string | null> {
  const refresh = getRefreshToken();
  if (!refresh) return null;
  try {
    const res = await fetch(`${API_URL}/api/v1/auth/refresh`, {
      body: JSON.stringify({ refresh_token: refresh }),
      headers: { "Content-Type": "application/json" },
      method: "POST",
    });
    if (!res.ok) return null;
    const data = await res.json();
    if (typeof data.access_token === "string") {
      window.localStorage.setItem(TOKEN_KEY, data.access_token);
      if (typeof data.refresh_token === "string") {
        window.localStorage.setItem(REFRESH_KEY, data.refresh_token);
      }
      return data.access_token as string;
    }
    return null;
  } catch {
    return null;
  }
}

export interface ApiOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  skipAuth?: boolean;
}

/** Typed fetch wrapper: attaches Bearer token, parses the {"detail": ...} error envelope, refreshes once on 401. */
export async function api<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const { body, skipAuth, headers, ...rest } = options;
  const doFetch = async (token: string | null): Promise<Response> => {
    const reqHeaders: Record<string, string> = {
      ...(headers as Record<string, string> | undefined),
    };
    if (body !== undefined && !(body instanceof FormData)) {
      reqHeaders["Content-Type"] = "application/json";
    }
    if (token && !skipAuth) reqHeaders.Authorization = `Bearer ${token}`;
    return fetch(`${API_URL}${path}`, {
      ...rest,
      body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
      headers: reqHeaders,
    });
  };

  let res = await doFetch(getToken());
  if (res.status === 401 && !skipAuth) {
    const newToken = await refreshAccessToken();
    if (newToken) {
      res = await doFetch(newToken);
    } else {
      clearTokens();
      if (typeof window !== "undefined" && window.location.pathname !== "/login") {
        window.location.href = "/login";
      }
      throw new ApiRequestError(401, "Session expired. Please sign in again.");
    }
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      message = parseError(await res.json(), message);
    } catch {
      // Non-JSON error body; keep the fallback message.
    }
    throw new ApiRequestError(res.status, message);
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  if (!text) return undefined as T;
  return JSON.parse(text) as T;
}

export async function apiUpload<T>(path: string, formData: FormData): Promise<T> {
  return api<T>(path, { body: formData, method: "POST" });
}

/** SSE streaming for POST /workspaces/{workspace_id}/chat/stream. Workspace is taken from payload.workspace_id. */
export async function streamChat(
  payload: Record<string, unknown>,
  onEvent: (event: string, data: Record<string, unknown>) => void,
  signal?: AbortSignal,
): Promise<void> {
  const token = getToken();
  const workspaceId = typeof payload.workspace_id === "string" ? payload.workspace_id : "";
  if (!workspaceId) throw new ApiRequestError(400, "Select a workspace before chatting.");
  const res = await fetch(`${API_URL}/api/v1/workspaces/${encodeURIComponent(workspaceId)}/chat/stream`, {
    body: JSON.stringify(payload),
    headers: {
      Authorization: token ? `Bearer ${token}` : "",
      "Content-Type": "application/json",
    },
    method: "POST",
    signal,
  });
  if (!res.ok) {
    let message = `Stream failed (${res.status})`;
    try {
      message = parseError(await res.json(), message);
    } catch {
      // keep fallback
    }
    throw new ApiRequestError(res.status, message);
  }
  if (!res.body) throw new Error("Streaming not supported by this response.");
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  const dispatch = (raw: string) => {
    const lines = raw.split("\n");
    let event = "message";
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
    }
    if (dataLines.length === 0) return;
    const joined = dataLines.join("\n");
    try {
      onEvent(event, JSON.parse(joined) as Record<string, unknown>);
    } catch {
      onEvent(event, { text: joined });
    }
  };
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx = buffer.indexOf("\n\n");
    while (idx !== -1) {
      dispatch(buffer.slice(0, idx));
      buffer = buffer.slice(idx + 2);
      idx = buffer.indexOf("\n\n");
    }
  }
  if (buffer.trim()) dispatch(buffer);
}
