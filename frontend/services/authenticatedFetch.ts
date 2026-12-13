import { getAccessToken, setAccessToken } from "@/lib/accessToken";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

let refreshInFlight: Promise<string | null> | null = null;

function expireSession() {
  setAccessToken(null);
  window.dispatchEvent(new Event("auth:expired"));
}

function refreshAccessToken(): Promise<string | null> {
  if (refreshInFlight) return refreshInFlight;

  refreshInFlight = (async () => {
    const response = await fetch(`${API_BASE_URL}/api/auth/refresh`, {
      method: "POST",
      credentials: "include",
    });

    if (response.status === 401) {
      expireSession();
      return null;
    }
    if (!response.ok) {
      throw new Error(`Session refresh failed with HTTP ${response.status}.`);
    }

    const tokens = await response.json() as { access_token?: unknown };
    if (typeof tokens.access_token !== "string") {
      throw new Error("Session refresh returned an invalid token response.");
    }

    setAccessToken(tokens.access_token);
    return tokens.access_token;
  })().finally(() => {
    refreshInFlight = null;
  });

  return refreshInFlight;
}

export async function authenticatedFetch(input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> {
  const send = (token: string | null) => {
    const headers = new Headers(init.headers);
    if (token) headers.set("Authorization", `Bearer ${token}`);
    else headers.delete("Authorization");
    return fetch(input, { ...init, credentials: init.credentials ?? "include", headers });
  };
  const token = typeof window === "undefined" ? null : getAccessToken();
  const response = await send(token);
  if (response.status !== 401 || typeof window === "undefined") return response;

  const refreshedToken = await refreshAccessToken();
  return refreshedToken ? send(refreshedToken) : response;
}

export async function getValidAccessToken(): Promise<string | null> {
  if (typeof window === "undefined") return null;
  const response = await authenticatedFetch(`${API_BASE_URL}/api/auth/me`);
  return response.ok ? getAccessToken() : null;
}
