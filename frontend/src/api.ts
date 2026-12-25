/** Thin API client. Demo tokens come from the dev issuer for the selected role (development only). */

export const ROLES = [
  "ed_coordinator",
  "bed_manager",
  "nursing_shift_coordinator",
  "incident_commander",
  "transfer_coordinator",
  "clinician_approver",
  "governance_auditor",
] as const;
export type Role = (typeof ROLES)[number];

export class ApiProblem extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, detail: string) {
    super(detail);
    this.status = status;
    this.code = code;
  }
}

const TOKEN_KEY = "coord.token";
const ROLE_KEY = "coord.role";

export function currentRole(): Role {
  const stored = typeof localStorage !== "undefined" ? localStorage.getItem(ROLE_KEY) : null;
  return (ROLES as readonly string[]).includes(stored ?? "") ? (stored as Role) : "ed_coordinator";
}

export async function loginAs(role: Role): Promise<void> {
  const res = await fetch("/api/v1/auth/dev-token", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ role }),
  });
  if (!res.ok) throw new ApiProblem(res.status, "LOGIN_FAILED", "Could not obtain a demo token.");
  const body = await res.json();
  localStorage.setItem(TOKEN_KEY, body.access_token);
  localStorage.setItem(ROLE_KEY, role);
}

async function ensureToken(): Promise<string> {
  let token = localStorage.getItem(TOKEN_KEY);
  if (!token) {
    await loginAs(currentRole());
    token = localStorage.getItem(TOKEN_KEY);
  }
  return token!;
}

export async function tokenFor(role: Role): Promise<string> {
  const res = await fetch("/api/v1/auth/dev-token", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ role }),
  });
  if (!res.ok) throw new ApiProblem(res.status, "LOGIN_FAILED", "Could not obtain a demo token.");
  return (await res.json()).access_token as string;
}

export async function api<T = unknown>(path: string, init: RequestInit & { idempotencyKey?: string; token?: string } = {}): Promise<T> {
  const token = init.token ?? (await ensureToken());
  const headers: Record<string, string> = { authorization: `Bearer ${token}` };
  if (init.body !== undefined) headers["content-type"] = "application/json";
  if (init.idempotencyKey) headers["idempotency-key"] = init.idempotencyKey;
  const res = await fetch(`/api${path}`, { ...init, headers: { ...headers, ...(init.headers as Record<string, string>) } });
  const text = await res.text();
  const body = text ? JSON.parse(text) : null;
  if (!res.ok) {
    throw new ApiProblem(res.status, body?.code ?? "HTTP_ERROR", body?.detail ?? res.statusText);
  }
  return body as T;
}

export function newKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export const STATES = ["PROPOSED", "APPROVED", "EXECUTING", "SUCCEEDED", "FAILED", "UNKNOWN_OUTCOME"] as const;
