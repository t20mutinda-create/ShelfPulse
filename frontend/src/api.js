const API_BASE = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000/api";

function getTokens() {
  return {
    access: localStorage.getItem("sp_access") || "",
    refresh: localStorage.getItem("sp_refresh") || "",
  };
}

export function saveTokens(access, refresh) {
  if (access) localStorage.setItem("sp_access", access);
  if (refresh) localStorage.setItem("sp_refresh", refresh);
}

export function clearTokens() {
  localStorage.removeItem("sp_access");
  localStorage.removeItem("sp_refresh");
}

async function refreshAccessToken() {
  const { refresh } = getTokens();
  if (!refresh) return null;
  const response = await fetch(`${API_BASE}/auth/refresh/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh }),
  });
  if (!response.ok) return null;
  const data = await response.json();
  if (data.access) {
    saveTokens(data.access, data.refresh || refresh);
    return data.access;
  }
  return null;
}

export async function apiFetch(path, { method = "GET", body = null, isFormData = false, retry = true } = {}) {
  const { access } = getTokens();
  const headers = {};
  if (!isFormData) {
    headers["Content-Type"] = "application/json";
  }
  if (access) {
    headers.Authorization = `Bearer ${access}`;
  }

  const response = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: isFormData ? body : body ? JSON.stringify(body) : null,
  });

  if (response.status === 401 && retry && !path.startsWith("/auth/")) {
    const nextAccess = await refreshAccessToken();
    if (nextAccess) {
      return apiFetch(path, { method, body, isFormData, retry: false });
    }
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    let msg = `Request failed (${response.status})`;
    if (typeof data === "string" && data.trim()) {
      msg = data;
    } else if (data && typeof data === "object") {
      if (typeof data.detail === "string") {
        msg = data.detail;
      } else {
        const found = Object.values(data).flat().find((v) => typeof v === "string");
        if (found) msg = found;
      }
    }
    throw new Error(msg);
  }
  return data;
}