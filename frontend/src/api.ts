import type { Health, MessageInput, ProfileFields, Session, SupportFormat, UserProfile } from "./types";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new Error("Cannot reach the server. Check that the backend is running.");
  }
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail =
      typeof body === "object" && body !== null && "detail" in body
        ? body.detail
        : null;
    throw new ApiError(
      response.status,
      typeof detail === "string" ? detail : `Request failed (HTTP ${response.status}).`,
    );
  }
  return response.json() as Promise<T>;
}

const userPath = (id: string) => `/users/${encodeURIComponent(id)}`;
const sessionPath = (id: string) => `/sessions/${encodeURIComponent(id)}`;
const json = (method: string, body: unknown): RequestInit => ({
  method,
  body: JSON.stringify(body),
});

export const api = {
  health: () => request<Health>("/health"),
  createUser: (fields: ProfileFields = {}) =>
    request<UserProfile>("/users", json("POST", fields)),
  getProfile: (userId: string) => request<UserProfile>(`${userPath(userId)}/profile`),
  updateProfile: (userId: string, expectedVersion: number, fields: ProfileFields) =>
    request<UserProfile>(
      `${userPath(userId)}/profile`,
      json("PUT", { ...fields, expectedVersion }),
    ),
  createSession: (userId: string) =>
    request<Session>(`${userPath(userId)}/sessions`, json("POST", {})),
  getSession: (sessionId: string) => request<Session>(sessionPath(sessionId)),
  sendMessage: (sessionId: string, input: MessageInput) =>
    request<unknown>(`${sessionPath(sessionId)}/messages`, json("POST", input)),
  selectDirection: (sessionId: string, direction: string, expectedProfileVersion: number) =>
    request<unknown>(
      `${sessionPath(sessionId)}/direction`,
      json("POST", { direction, expectedProfileVersion }),
    ),
  setFormat: (sessionId: string, supportFormat: SupportFormat, expectedProfileVersion: number) =>
    request<unknown>(
      `${sessionPath(sessionId)}/support-format`,
      json("POST", { supportFormat, expectedProfileVersion }),
    ),
};
