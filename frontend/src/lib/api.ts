/** Typed-ish fetch layer for the SENTINEL API. All endpoints are relative to /api. */

export class ApiError extends Error {
  status: number;
  code: string;
  fields?: { field: string; message: string }[];
  ref?: string;

  constructor(message: string, status = 0, code = "network_error", fields?: { field: string; message: string }[], ref?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fields = fields;
    this.ref = ref;
  }
}

const BASE = "/api";

async function parseError(res: Response): Promise<ApiError> {
  let message = `Request failed (${res.status})`;
  let code = "http_error";
  let fields: { field: string; message: string }[] | undefined;
  let ref: string | undefined;
  try {
    const data = await res.json();
    if (data && typeof data === "object") {
      const err = data.error as Record<string, any> | undefined;
      if (data.detail && typeof data.detail === "string") message = data.detail;
      else if (err?.message) message = String(err.message);
      else if (Array.isArray(data.detail)) {
        const mapped: { field: string; message: string }[] = data.detail.map((d: any) => ({ field: Array.isArray(d.loc) ? d.loc.filter((p: any) => !["body", "query", "path"].includes(p)).join(".") : "request", message: String(d.msg || "invalid value") }));
        fields = mapped;
        message = mapped.map((f) => `${f.field}: ${f.message}`).join("; ");
      }
      if (err?.code) code = String(err.code);
      if (Array.isArray(err?.fields)) fields = err.fields;
      if (err?.ref) ref = String(err.ref);
    }
  } catch {
    /* non-JSON error body */
  }
  return new ApiError(message, res.status, code, fields, ref);
}

async function request<T = any>(method: string, path: string, body?: any, opts: { form?: FormData; signal?: AbortSignal } = {}): Promise<T> {
  const init: RequestInit = { method, signal: opts.signal, headers: {} };
  if (opts.form) {
    init.body = opts.form;
  } else if (body !== undefined) {
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, init);
  } catch (e: any) {
    if (e?.name === "AbortError") throw e;
    throw new ApiError("Cannot reach the SENTINEL backend. Is the local server running?", 0, "network_error");
  }
  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) return (await res.json()) as T;
  return (await res.text()) as unknown as T;
}

export const api = {
  get: <T = any>(path: string, signal?: AbortSignal) => request<T>("GET", path, undefined, { signal }),
  post: <T = any>(path: string, body?: any) => request<T>("POST", path, body ?? {}),
  put: <T = any>(path: string, body?: any) => request<T>("PUT", path, body ?? {}),
  patch: <T = any>(path: string, body?: any) => request<T>("PATCH", path, body ?? {}),
  del: <T = any>(path: string) => request<T>("DELETE", path),
  upload: <T = any>(path: string, form: FormData) => request<T>("POST", path, undefined, { form }),
};

export function apiUrl(path: string): string {
  return `${BASE}${path}`;
}

/** Fetch a file endpoint with error handling and return it as a Blob plus suggested filename. */
export async function fetchBlob(path: string): Promise<{ blob: Blob; filename: string | null }> {
  const res = await fetch(`${BASE}${path}`);
  if (!res.ok) throw await parseError(res);
  const cd = res.headers.get("content-disposition") || "";
  let filename: string | null = null;
  const star = /filename\*=UTF-8''([^;]+)/i.exec(cd);
  const plain = /filename="?([^";]+)"?/i.exec(cd);
  if (star) {
    try {
      filename = decodeURIComponent(star[1]);
    } catch {
      filename = star[1];
    }
  } else if (plain) {
    filename = plain[1];
  }
  return { blob: await res.blob(), filename };
}

/** Trigger a browser download for an API endpoint. */
export async function downloadFrom(path: string, fallbackName: string): Promise<void> {
  const { blob, filename } = await fetchBlob(path);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename || fallbackName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

export function downloadText(filename: string, content: string, mime = "application/json"): void {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}
