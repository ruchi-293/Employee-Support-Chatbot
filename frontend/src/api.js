export const APP_NAME = import.meta.env.VITE_APP_NAME || "Acme Support";
const BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

// sessionStorage: the token is cleared when the tab closes. No API keys ever live in the frontend.
let token = sessionStorage.getItem("token");
export const getToken = () => token;
export function setToken(t) {
  token = t;
  t ? sessionStorage.setItem("token", t) : sessionStorage.removeItem("token");
}

export async function api(path, { method = "GET", body, form } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body) headers["Content-Type"] = "application/json";
  let res;
  try {
    res = await fetch(BASE + path, { method, headers, body: form ?? (body ? JSON.stringify(body) : undefined) });
  } catch {
    throw new Error("Can't reach the server. Check your connection and try again.");
  }
  if (res.status === 401 && token) {
    setToken(null);
    window.dispatchEvent(new Event("auth-expired"));
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : (j.detail || []).map((d) => d.msg).join("; ") || msg;
    } catch { /* non-JSON error body */ }
    throw new Error(msg);
  }
  return res.status === 204 ? null : res.json();
}

export const fmtDate = (iso) => (iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "");
