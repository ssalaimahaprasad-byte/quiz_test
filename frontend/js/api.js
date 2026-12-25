/* Shared API client, auth storage, XSS escaping, and download helpers. */
// Defaults to same-origin ("") on Vercel & local FastAPI server (never hardcoded to localhost).
const API_BASE = (window.APP_CONFIG && typeof window.APP_CONFIG.API_BASE === "string")
  ? window.APP_CONFIG.API_BASE.replace(/\/$/, "")
  : "";

const Auth = {
  _keys(role) {
    return role === "admin"
      ? { token: "quiz_admin_token", user: "quiz_admin_user" }
      : { token: "quiz_student_token", user: "quiz_student_user" };
  },
  getToken(role) {
    const k = this._keys(role);
    return sessionStorage.getItem(k.token) || localStorage.getItem(k.token);
  },
  getUser(role) {
    const k = this._keys(role);
    try {
      const raw = sessionStorage.getItem(k.user) || localStorage.getItem(k.user);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  },
  getActiveRole() {
    if (this.getToken("admin")) return "admin";
    if (this.getToken("student")) return "student";
    return null;
  },
  setSession(role, token, user, remember = true) {
    // Always clear any previous session first so roles never collide
    this.clearAll();
    const k = this._keys(role);
    const store = remember ? localStorage : sessionStorage;
    store.setItem(k.token, token);
    store.setItem(k.user, JSON.stringify(user));
  },
  clear(role) {
    const k = this._keys(role);
    sessionStorage.removeItem(k.token);
    sessionStorage.removeItem(k.user);
    localStorage.removeItem(k.token);
    localStorage.removeItem(k.user);
  },
  clearAll() {
    this.clear("admin");
    this.clear("student");
  },
  async logout() {
    const role = this.getActiveRole();
    const token = role ? this.getToken(role) : null;
    if (token) {
      try {
        await fetch(`${API_BASE}/api/auth/logout`, {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
        });
      } catch {
        // Proceed clearing client session even if network fails
      }
    }
    this.clearAll();
    window.location.replace("login.html");
  },
  requireRole(role) {
    const token = this.getToken(role);
    if (!token) {
      const otherRole = role === "admin" ? "student" : "admin";
      if (this.getToken(otherRole)) {
        window.location.replace("login.html?error=access_denied");
      } else {
        window.location.replace("login.html");
      }
      return false;
    }
    return true;
  },
};

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatDate(isoStr) {
  if (!isoStr) return "—";
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return isoStr;
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatDuration(seconds) {
  const s = Math.max(0, Math.floor(seconds || 0));
  const hrs = Math.floor(s / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const secs = s % 60;
  if (hrs > 0) {
    return `${String(hrs).padStart(2, "0")}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  }
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

async function apiRequest(path, { method = "GET", body = null, role = null, isFormData = false } = {}) {
  const headers = {};
  if (role) {
    const token = Auth.getToken(role);
    if (token) headers["Authorization"] = `Bearer ${token}`;
  }
  let payload = undefined;
  if (body !== null) {
    if (isFormData) {
      payload = body;
    } else {
      headers["Content-Type"] = "application/json";
      payload = JSON.stringify(body);
    }
  }

  let resp;
  try {
    resp = await fetch(`${API_BASE}${path}`, { method, headers, body: payload });
  } catch {
    throw new Error("Network error: unable to reach the server. Please check your connection.");
  }

  if (resp.status === 401 && role && !path.includes("/login")) {
    Auth.clear(role);
    window.location.replace("login.html?expired=1");
    throw new Error("Session expired. Redirecting to login...");
  }

  if (resp.status === 403 && role === "admin" && path === "/api/admin/dashboard") {
    Auth.clear("admin");
    window.location.replace("login.html?error=access_denied");
    throw new Error("Access denied.");
  }

  let data = null;
  const ct = resp.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    data = await resp.json();
  } else {
    data = await resp.text();
  }

  if (!resp.ok) {
    let msg = "Request failed.";
    if (data && typeof data === "object") {
      if (typeof data.detail === "string") msg = data.detail;
      else if (Array.isArray(data.detail)) msg = data.detail.map((e) => e.msg || JSON.stringify(e)).join("; ");
      else if (data.message) msg = data.message;
    } else if (typeof data === "string" && data) {
      msg = data;
    }
    const err = new Error(msg);
    err.status = resp.status;
    throw err;
  }
  return data;
}

async function downloadFile(path, filename, role) {
  const headers = {};
  const token = Auth.getToken(role);
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const resp = await fetch(`${API_BASE}${path}`, { headers });
  if (!resp.ok) {
    let errMsg = "Download failed.";
    try {
      const j = await resp.json();
      if (j.detail) errMsg = j.detail;
    } catch {}
    throw new Error(errMsg);
  }
  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
