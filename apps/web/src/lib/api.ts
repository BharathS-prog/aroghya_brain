import { supabase } from "./supabase";

const DEFAULT_API_URL = "http://localhost:8001";

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;
  requestId: string | null;

  constructor(
    message: string,
    options: { status: number; code: string; details?: unknown; requestId?: string | null },
  ) {
    super(message);
    this.name = "ApiError";
    this.status = options.status;
    this.code = options.code;
    this.details = options.details ?? null;
    this.requestId = options.requestId ?? null;
  }
}

export function apiBaseUrl(): string {
  return (import.meta.env.VITE_API_URL || DEFAULT_API_URL).replace(/\/+$/, "");
}

export async function getAccessToken(): Promise<string | null> {
  if (!supabase) {
    return null;
  }
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token ?? null;
}

interface ErrorEnvelope {
  error?: { code?: string; message?: string; details?: unknown };
  request_id?: string;
}

function parseErrorPayload(payload: unknown, status: number): ApiError {
  const envelope = (payload ?? {}) as ErrorEnvelope;
  const code = envelope.error?.code || "DEFAULT";
  const message = envelope.error?.message || `Request failed with status ${status}.`;
  return new ApiError(message, {
    status,
    code,
    details: envelope.error?.details ?? null,
    requestId: envelope.request_id ?? null,
  });
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  formData?: FormData;
  signal?: AbortSignal;
}

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const token = await getAccessToken();
  const headers: Record<string, string> = { Accept: "application/json" };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  let body: BodyInit | undefined;
  if (options.formData) {
    body = options.formData;
  } else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }

  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl()}${path}`, {
      method: options.method ?? "GET",
      headers,
      body,
      signal: options.signal,
    });
  } catch (error) {
    if ((error as Error).name === "AbortError") {
      throw error;
    }
    throw new ApiError("Could not reach the server.", {
      status: 0,
      code: "NETWORK_ERROR",
    });
  }

  if (!response.ok) {
    let payload: unknown;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    throw parseErrorPayload(payload, response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export interface UploadResult<T> {
  data: T;
  status: number;
}

export async function uploadDocumentWithProgress<T>(
  path: string,
  formData: FormData,
  onProgress: (percent: number) => void,
): Promise<UploadResult<T>> {
  const token = await getAccessToken();
  return new Promise<UploadResult<T>>((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `${apiBaseUrl()}${path}`);
    request.setRequestHeader("Accept", "application/json");
    if (token) {
      request.setRequestHeader("Authorization", `Bearer ${token}`);
    }
    request.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) {
        onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)));
      }
    };
    request.onerror = () => {
      reject(new ApiError("Could not reach the server.", { status: 0, code: "NETWORK_ERROR" }));
    };
    request.onload = () => {
      let payload: unknown;
      try {
        payload = request.responseText ? JSON.parse(request.responseText) : null;
      } catch {
        payload = null;
      }
      if (request.status >= 200 && request.status < 300) {
        onProgress(100);
        resolve({ data: payload as T, status: request.status });
        return;
      }
      reject(parseErrorPayload(payload, request.status));
    };
    request.send(formData);
  });
}

export function errorCode(error: unknown): string {
  if (error instanceof ApiError) {
    return error.code || "DEFAULT";
  }
  return "DEFAULT";
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message || "The request failed.";
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return "The request failed.";
}

export function duplicateDocumentId(error: unknown): string | null {
  if (!(error instanceof ApiError) || error.code !== "DUPLICATE_DOCUMENT") {
    return null;
  }
  const details = error.details as { document?: { id?: unknown } } | null;
  const id = details?.document?.id;
  return typeof id === "string" && id ? id : null;
}
