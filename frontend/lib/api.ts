import type { AppUser, CalEvent, ConflictPayload, EventInput } from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

export type MutationResult = { ok: true; event: CalEvent } | { ok: false; conflict: ConflictPayload };

async function request<T>(token: string, path: string, init: RequestInit = {}): Promise<{ status: number; data: T }> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, ...(init.headers || {}) },
    cache: "no-store",
  });
  if (res.status === 204) return { status: 204, data: undefined as T };
  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
    /* non-JSON body */
  }
  if (!res.ok && res.status !== 409) {
    const d = (data || {}) as { error?: string; message?: string; detail?: unknown };
    const msg = d.message || (typeof d.detail === "string" ? d.detail : "") || `Request failed (${res.status})`;
    throw new ApiError(res.status, d.error || "error", msg);
  }
  return { status: res.status, data: data as T };
}

export function makeApi(token: string) {
  return {
    listEvents: (startIso: string, endIso: string) =>
      request<CalEvent[]>(token, `/events?start=${encodeURIComponent(startIso)}&end=${encodeURIComponent(endIso)}`).then(
        (r) => r.data,
      ),

    getUsers: () => request<AppUser[]>(token, "/users").then((r) => r.data),

    me: () => request<AppUser>(token, "/me").then((r) => r.data),

    regenerateKey: () => request<{ api_key: string }>(token, "/me/api-key", { method: "POST" }).then((r) => r.data),

    checkEvent: (input: EventInput, excludeId?: string) =>
      request<{ conflict: false } | ({ conflict: true } & ConflictPayload)>(
        token,
        `/events/check${excludeId ? `?exclude_id=${encodeURIComponent(excludeId)}` : ""}`,
        { method: "POST", body: JSON.stringify(input) },
      ).then((r) => r.data),

    createEvent: async (input: EventInput): Promise<MutationResult> => {
      const r = await request<CalEvent | ConflictPayload>(token, "/events", {
        method: "POST",
        body: JSON.stringify(input),
      });
      return r.status === 409 ? { ok: false, conflict: r.data as ConflictPayload } : { ok: true, event: r.data as CalEvent };
    },

    updateEvent: async (id: string, input: Partial<EventInput>): Promise<MutationResult> => {
      const r = await request<CalEvent | ConflictPayload>(token, `/events/${encodeURIComponent(id)}`, {
        method: "PATCH",
        body: JSON.stringify(input),
      });
      return r.status === 409 ? { ok: false, conflict: r.data as ConflictPayload } : { ok: true, event: r.data as CalEvent };
    },

    deleteEvent: (id: string) =>
      request<void>(token, `/events/${encodeURIComponent(id)}`, { method: "DELETE" }).then(() => undefined),
  };
}

export type Api = ReturnType<typeof makeApi>;
