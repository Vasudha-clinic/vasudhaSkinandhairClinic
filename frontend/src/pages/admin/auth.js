// Admin session helpers: Bearer-token sessions with one silent refresh retry.
// Tokens live in sessionStorage (cleared when the tab closes).
export const ADMIN_AUTH_KEY = "vasudha_admin_auth";

export function readAuth() {
  try {
    const parsed = JSON.parse(sessionStorage.getItem(ADMIN_AUTH_KEY) || "null");
    return parsed && parsed.access_token ? parsed : null;
  } catch {
    return null;
  }
}

export function saveAuth(data) {
  sessionStorage.setItem(ADMIN_AUTH_KEY, JSON.stringify(data));
}

export function clearAuth() {
  sessionStorage.removeItem(ADMIN_AUTH_KEY);
}

async function refreshAccessToken() {
  const auth = readAuth();
  if (!auth?.refresh_token) return null;
  try {
    const res = await fetch(`${process.env.REACT_APP_BACKEND_URL}/api/admin/auth/refresh`, {
      method: "POST",
      headers: { Authorization: `Bearer ${auth.refresh_token}` },
    });
    if (!res.ok) return null;
    const data = await res.json();
    saveAuth({ ...auth, access_token: data.access_token });
    return data.access_token;
  } catch {
    return null;
  }
}

/** Authenticated admin API call; refreshes the access token once on 401. */
export async function adminFetch(path, options = {}) {
  const auth = readAuth();
  if (!auth) {
    const err = new Error("Not authenticated");
    err.status = 401;
    throw err;
  }
  const headers = { ...(options.headers || {}) };
  if (options.body) headers["Content-Type"] = "application/json";
  const call = (token) =>
    fetch(`${process.env.REACT_APP_BACKEND_URL}/api${path}`, {
      ...options,
      headers: { ...headers, Authorization: `Bearer ${token}` },
    });
  let res = await call(auth.access_token);
  if (res.status === 401) {
    const fresh = await refreshAccessToken();
    if (fresh) res = await call(fresh);
  }
  if (res.status === 401 || res.status === 403) {
    const err = new Error("Session expired");
    err.status = res.status;
    throw err;
  }
  let body = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  if (!res.ok) {
    const d = body?.detail;
    const msg =
      typeof d === "string"
        ? d
        : Array.isArray(d)
        ? d.map((x) => x?.msg).filter(Boolean).join(", ")
        : "Something went wrong. Please try again.";
    const err = new Error(msg);
    err.status = res.status;
    throw err;
  }
  return body;
}
