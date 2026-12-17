import type { ProblemDetails } from "../types";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";

export class ApiError extends Error {
  problem: ProblemDetails;

  constructor(problem: ProblemDetails) {
    super(problem.detail || problem.title);
    this.name = "ApiError";
    this.problem = problem;
  }
}

let authToken: string | null = localStorage.getItem("rankwise_token");

export function setAuthToken(token: string | null) {
  authToken = token;
  if (token) {
    localStorage.setItem("rankwise_token", token);
  } else {
    localStorage.removeItem("rankwise_token");
  }
}

export function getAuthToken(): string | null {
  return authToken;
}

export function resolveBackendUrl(pathOrUrl: string): string {
  if (/^https?:\/\//i.test(pathOrUrl)) {
    return pathOrUrl;
  }
  if (/^https?:\/\//i.test(API_BASE)) {
    const origin = new URL(API_BASE).origin;
    return `${origin}${pathOrUrl.startsWith("/") ? "" : "/"}${pathOrUrl}`;
  }
  return pathOrUrl;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers);
  if (authToken && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${authToken}`);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });

  if (!resp.ok) {
    let problem: ProblemDetails;
    try {
      problem = (await resp.json()) as ProblemDetails;
    } catch {
      problem = {
        type: "about:blank",
        title: resp.statusText || "Request failed",
        status: resp.status,
        detail: `HTTP ${resp.status}`,
        code: "http_error",
      };
    }
    throw new ApiError(problem);
  }

  if (resp.status === 204) {
    return undefined as T;
  }
  return (await resp.json()) as T;
}

export function newIdempotencyKey(): string {
  return typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID()
    : `idem-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}
