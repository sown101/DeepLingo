export type ApiErrorKind =
  | "unauthorized"
  | "validation"
  | "not_found"
  | "conflict"
  | "server"
  | "network"
  | "timeout"
  | "parse"
  | "ambiguous";

export interface ApiErrorDetail {
  code?: string;
  message?: string;
  raw?: unknown;
}

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  readonly detail: ApiErrorDetail;

  constructor(kind: ApiErrorKind, status: number | null, detail: ApiErrorDetail) {
    super(detail.message ?? detail.code ?? kind);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.detail = detail;
  }
}

export function detailFromResponse(body: unknown): ApiErrorDetail {
  if (body && typeof body === "object") {
    const obj = body as Record<string, unknown>;
    const nested = obj.detail;
    if (typeof nested === "string") return { message: nested, raw: body };
    if (nested && typeof nested === "object") {
      const d = nested as Record<string, unknown>;
      return {
        code: typeof d.code === "string" ? d.code : undefined,
        message: typeof d.message === "string" ? d.message : undefined,
        raw: body,
      };
    }
    return { raw: body };
  }
  return { raw: body };
}

export function isRetryable(error: ApiError): boolean {
  return error.kind === "network" || error.kind === "timeout" || error.kind === "server";
}
