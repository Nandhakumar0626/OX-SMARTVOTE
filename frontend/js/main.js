/* =========================================================
   OX SMARTVOTE (OX7) - Core Frontend Utilities & API Helper
   ========================================================= */

const OX_CONFIG = {
  APP_NAME: "OX SMARTVOTE",
  PROJECT_CODE: "OX7",
  API_BASE_URL:
    window.location.protocol === "file:"
      ? "http://127.0.0.1:5000/api"
      : `${window.location.origin}/api`,
  SESSION_KEY: "ox7_session"
};

/**
 * Role to Dashboard mapping (based on Master Folder Structure)
 */
const OX_ROLE_ROUTES = {
  super_admin: "dashboards/super-admin.html",
  organization_admin: "dashboards/organization-admin.html",
  senior_admin: "dashboards/organization-admin.html",
  election_officer: "dashboards/organization-admin.html",
  candidate: "dashboards/candidate.html",
  voter: "dashboards/voter.html",
  independent_auditor: "dashboards/auditor.html"
};

/**
 * Save user session in localStorage (used for frontend flow & token storage)
 */
function saveSession(sessionData) {
  localStorage.setItem(OX_CONFIG.SESSION_KEY, JSON.stringify(sessionData));
}

/**
 * Get current logged-in session object or null
 */
function getSession() {
  try {
    const raw = localStorage.getItem(OX_CONFIG.SESSION_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (err) {
    console.error("Invalid session data:", err);
    return null;
  }
}

/**
 * Clear user session on logout
 */
function clearSession() {
  localStorage.removeItem(OX_CONFIG.SESSION_KEY);
}

/**
 * Resolve dashboard path based on role
 */
function getDashboardPathByRole(role, prefix = "") {
  const route = OX_ROLE_ROUTES[role] || "dashboards/voter.html";
  return `${prefix}${route}`;
}

/**
 * Display a Bootstrap alert inside a target container element
 */
function showAlert(containerId, message, type = "info") {
  const container = document.getElementById(containerId);
  if (!container) return;

  const allowedTypes = ["success", "danger", "warning", "info", "primary"];
  const safeType = allowedTypes.includes(type) ? type : "info";

  container.innerHTML = "";
  const wrapper = document.createElement("div");
  wrapper.className = `alert alert-${safeType} alert-dismissible fade show`;
  wrapper.setAttribute("role", "alert");

  const textNode = document.createTextNode(message);
  wrapper.appendChild(textNode);

  const closeBtn = document.createElement("button");
  closeBtn.type = "button";
  closeBtn.className = "btn-close";
  closeBtn.setAttribute("data-bs-dismiss", "alert");
  closeBtn.setAttribute("aria-label", "Close");
  wrapper.appendChild(closeBtn);

  container.appendChild(wrapper);
}

/**
 * Reusable Fetch API wrapper for future Flask REST API calls
 */
async function apiRequest(endpoint, options = {}) {
  const session = getSession();
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {})
  };

  if (session && session.token) {
    headers["Authorization"] = `Bearer ${session.token}`;
  }

  const response = await fetch(`${OX_CONFIG.API_BASE_URL}${endpoint}`, {
    ...options,
    headers
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const rawMsg = data.error || data.message || data.msg || `Request failed (${response.status})`;
    if (response.status === 401) {
      throw new Error(`${rawMsg} (401) — Please sign in again on the Login page.`);
    }
    throw new Error(rawMsg);
  }
  return data;
}

/**
 * Auto-set footer year and highlight active nav link on page load
 */
document.addEventListener("DOMContentLoaded", () => {
  const yearElements = document.querySelectorAll("[data-ox-year]");
  const currentYear = new Date().getFullYear();
  yearElements.forEach((el) => {
    el.textContent = currentYear;
  });

  const currentPage = window.location.pathname.split("/").pop() || "index.html";
  document.querySelectorAll(".ox-nav-link").forEach((link) => {
    const href = link.getAttribute("href");
    if (href && href === currentPage) {
      link.classList.add("active");
    }
  });
});