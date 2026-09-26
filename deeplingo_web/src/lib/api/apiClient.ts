import { ApiError, detailFromResponse } from "./errors";
import type { AuthGateway } from "../auth/authGateway";

export type ApiMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export interface RequestOptions {
  method?: ApiMethod;
  body?: unknown;
  query?: Record<string, string>;
  timeoutMs?: number;
  signal?: AbortSignal;
}

export interface ApiClientOptions {
  baseUrl: string;
  authGateway: AuthGateway;
  onUnauthorized?: () => void;
}

const DEFAULT_TIMEOUT_MS = 20_000;

export type FetchLike = typeof fetch;

export class ApiClient {
  private readonly baseUrl: string;
  private readonly auth: AuthGateway;
  private readonly onUnauthorized?: () => void;

  constructor(options: ApiClientOptions) {
    this.baseUrl = options.baseUrl.replace(/\/+$/, "");
    this.auth = options.authGateway;
    this.onUnauthorized = options.onUnauthorized;
  }

  get<T>(path: string, options: RequestOptions = {}): Promise<T> {
    return this.request<T>("GET", path, options);
  }
  post<T>(path: string, body?: unknown, options: RequestOptions = {}): Promise<T> {
    return this.request<T>("POST", path, { ...options, body });
  }
  put<T>(path: string, body?: unknown, options: RequestOptions = {}): Promise<T> {
    return this.request<T>("PUT", path, { ...options, body });
  }

  async request<T>(method: ApiMethod, path: string, options: RequestOptions = {}): Promise<T> {
    if (!path.startsWith("/") || path.startsWith("//")) {
      throw new ApiError("validation", null, { message: `Invalid API path: ${path}` });
    }
    const session = await this.auth.currentSession();
    if (!session) {
      throw new ApiError("unauthorized", 401, { message: "Not signed in" });
    }
    const url = this.buildUrl(path, options.query);
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), options.timeoutMs ?? DEFAULT_TIMEOUT_MS);
    const external = options.signal;
    const onExternalAbort = () => controller.abort();
    external?.addEventListener("abort", onExternalAbort);
    try {
      const response = await fetch(url, {
        method,
        headers: {
          Accept: "application/json",
          ...(options.body !== undefined ? { "Content-Type": "application/json" } : {}),
          Authorization: `Bearer ${session.accessToken}`,
        },
        body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
        signal: controller.signal,
      });
      const parsed = await this.parseBody(response);
      if (response.status === 401) {
        this.onUnauthorized?.();
        throw new ApiError("unauthorized", 401, detailFromResponse(parsed));
      }
      if (!response.ok) {
        throw kindFromStatus(response.status, detailFromResponse(parsed));
      }
      if (parsed !== null && typeof parsed === "string") {
        throw new ApiError("parse", response.status, { message: "Non-JSON learner API response" });
      }
      return parsed as T;
    } catch (error) {
      if (error instanceof ApiError) throw error;
      if (isAbortError(error) && external?.aborted) {
        throw new ApiError("timeout", null, { message: "Request aborted" });
      }
      if (isAbortError(error)) {
        throw new ApiError("timeout", null, { message: "Request timed out" });
      }
      throw new ApiError("network", null, {
        message: "Network request failed",
        raw: String(error),
      });
    } finally {
      clearTimeout(timeout);
      external?.removeEventListener("abort", onExternalAbort);
    }
  }

  buildUrl(path: string, query?: Record<string, string>): string {
    const normalized = `${this.baseUrl}${path}`;
    if (!query || Object.keys(query).length === 0) return normalized;
    const params = new URLSearchParams(query);
    return `${normalized}?${params.toString()}`;
  }

  private async parseBody(response: Response): Promise<unknown> {
    const text = await response.text();
    if (!text) return null;
    try {
      return JSON.parse(text);
    } catch {
      // Non-JSON body: for error responses the status classification matters
      // more than the body; success with non-JSON is rejected by the caller.
      return text;
    }
  }
}

export function kindFromStatus(status: number, detail: ReturnType<typeof detailFromResponse>): ApiError {
  if (status === 401) return new ApiError("unauthorized", 401, detail);
  if (status === 404) return new ApiError("not_found", 404, detail);
  if (status === 409) return new ApiError("conflict", 409, detail);
  if (status === 400 || status === 422) return new ApiError("validation", status, detail);
  if (status >= 500) return new ApiError("server", status, detail);
  return new ApiError("server", status, detail);
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}
