/* =========================================================
   OX SMARTVOTE (OX7) - Core Frontend Utilities & API Helper
   ========================================================= */

const OX_CONFIG = {
  APP_NAME: "OnceVote",
  PROJECT_CODE: "ONCEVOTE",
  API_BASE_URL:
    window.location.protocol === "file:"
      ? "http://127.0.0.1:5000/api"
      : `${window.location.origin}/api`,
  SESSION_KEY: "ox7_session",
  VOTER_SESSION_KEY: "ox7_voter_session",
  BOOTH_LOCK_KEY: "ox7_booth_lock",
  SOUND_KEY: "ox7_sound_enabled"
};

/**
 * Role to Dashboard mapping (based on Master Folder Structure)
 */
const OX_ROLE_ROUTES = {
  admin: "dashboards/organization-admin.html",
  organization_admin: "dashboards/organization-admin.html",
  super_admin: "dashboards/organization-admin.html",
  voter: "dashboards/voter.html"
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

function saveVoterSession(sessionData) {
  sessionStorage.setItem(OX_CONFIG.VOTER_SESSION_KEY, JSON.stringify(sessionData));
}

function getVoterSession() {
  try {
    const raw = sessionStorage.getItem(OX_CONFIG.VOTER_SESSION_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (err) {
    return null;
  }
}

function clearVoterSession() {
  sessionStorage.removeItem(OX_CONFIG.VOTER_SESSION_KEY);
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
  const { useVoterSession = false, ...fetchOptions } = options;
  const session = useVoterSession ? getVoterSession() : getSession();
  const headers = {
    "Content-Type": "application/json",
    ...(fetchOptions.headers || {})
  };

  if (session && session.token) {
    headers["Authorization"] = `Bearer ${session.token}`;
  }

  const response = await fetch(`${OX_CONFIG.API_BASE_URL}${endpoint}`, {
    ...fetchOptions,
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
 * Auto-set footer year, highlight active nav link, and enforce Booth Lock on load
 */
function _resolveFrontendPrefix() {
  const scriptEl = document.querySelector('script[src*="js/main.js"]');
  const src = scriptEl ? scriptEl.getAttribute("src") || "" : "";
  return src.replace(/js\/main\.js.*$/, "");
}

function resolvePageUrl(relFromRoot) {
  const clean = String(relFromRoot || "").replace(/^\/+/, "");
  if (window.location.protocol !== "file:") {
    return `/${clean}`;
  }
  return `${_resolveFrontendPrefix()}${clean}`;
}

// ==================== WEB AUDIO BEEP FEEDBACK ====================
let _oxAudioCtx = null;

function isSoundEnabled() {
  return localStorage.getItem(OX_CONFIG.SOUND_KEY) !== "false";
}

function setSoundEnabled(enabled) {
  localStorage.setItem(OX_CONFIG.SOUND_KEY, enabled ? "true" : "false");
  _syncSoundToggleButtons();
}

function toggleSound() {
  const next = !isSoundEnabled();
  setSoundEnabled(next);
  if (next) playBeep("scan");
  return next;
}

function _syncSoundToggleButtons() {
  const on = isSoundEnabled();
  document.querySelectorAll("[data-ox-sound-toggle]").forEach((btn) => {
    btn.innerHTML = on
      ? '<i class="bi bi-volume-up-fill me-1"></i>Sound On'
      : '<i class="bi bi-volume-mute-fill me-1"></i>Muted';
    btn.className = on ? "btn btn-outline-info btn-sm" : "btn btn-outline-secondary btn-sm";
    btn.title = on ? "Click to mute kiosk beep sounds" : "Click to enable kiosk beep sounds";
  });
}

function playBeep(kind = "scan") {
  if (!isSoundEnabled()) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    if (!_oxAudioCtx) _oxAudioCtx = new AudioCtx();
    if (_oxAudioCtx.state === "suspended") {
      _oxAudioCtx.resume().catch(() => {});
    }

    const now = _oxAudioCtx.currentTime;
    const tone = (freq, startOffset, duration, type = "sine", peakGain = 0.14) => {
      const osc = _oxAudioCtx.createOscillator();
      const gain = _oxAudioCtx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, now + startOffset);
      gain.gain.setValueAtTime(0.0001, now + startOffset);
      gain.gain.exponentialRampToValueAtTime(peakGain, now + startOffset + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + startOffset + duration);
      osc.connect(gain);
      gain.connect(_oxAudioCtx.destination);
      osc.start(now + startOffset);
      osc.stop(now + startOffset + duration + 0.02);
    };

    if (kind === "success") {
      tone(587.33, 0, 0.11, "sine", 0.15);
      tone(880, 0.12, 0.18, "sine", 0.16);
    } else if (kind === "error") {
      tone(240, 0, 0.13, "triangle", 0.18);
      tone(185, 0.16, 0.19, "triangle", 0.18);
    } else if (kind === "lock") {
      tone(660, 0, 0.09, "sine", 0.14);
      tone(493.88, 0.10, 0.12, "sine", 0.14);
    } else if (kind === "unlock") {
      tone(493.88, 0, 0.09, "sine", 0.14);
      tone(783.99, 0.10, 0.14, "sine", 0.15);
    } else {
      tone(880, 0, 0.09, "sine", 0.13);
    }
  } catch (err) {
    // Audio playback is best-effort
  }
}

// ==================== BOOTH LOCK / SINGLE-SYSTEM GUARD ====================
function getBoothLock() {
  try {
    const raw = localStorage.getItem(OX_CONFIG.BOOTH_LOCK_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && parsed.locked ? parsed : null;
  } catch (err) {
    return null;
  }
}

function isBoothLocked() {
  return Boolean(getBoothLock());
}

function activateBoothLock(opts = {}) {
  const session = getSession();
  const state = {
    locked: true,
    electionId: opts.electionId ? String(opts.electionId) : "",
    adminUsername: opts.adminUsername || session?.uniqueIdentifier || "",
    lockedAt: new Date().toISOString()
  };
  localStorage.setItem(OX_CONFIG.BOOTH_LOCK_KEY, JSON.stringify(state));
  // Clear Organizer JWT so voters on the kiosk laptop cannot extract admin tokens
  clearSession();
  playBeep("lock");
  return state;
}

async function unlockBoothWithCredentials(username, password) {
  const data = await apiRequest("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username: String(username || "").trim(), password: String(password || "") })
  });
  saveSession({
    token: data.token,
    user: data.user,
    uniqueIdentifier: data.user?.username || username,
    role: data.user?.role || "admin",
    organizationId: data.user?.organization_id || null,
    isPreview: false
  });
  localStorage.removeItem(OX_CONFIG.BOOTH_LOCK_KEY);
  playBeep("unlock");
  return data;
}

function getLockedKioskUrl() {
  const lock = getBoothLock();
  const q = lock && lock.electionId ? `?election_id=${encodeURIComponent(lock.electionId)}` : "";
  return resolvePageUrl(`pages/verification/face-liveness.html${q}`);
}

function _isBoothPagePath() {
  const p = (window.location.pathname || "").toLowerCase();
  return (
    p.endsWith("/iris") ||
    p.endsWith("/vote") ||
    p.includes("face-liveness.html") ||
    p.includes("voter-otp.html") ||
    p.includes("dashboards/voter.html") ||
    p.includes("receipt.html")
  );
}

function openBoothUnlockModal(options = {}) {
  const { redirectToAdmin = false, onUnlocked = null } = options;
  let modalEl = document.getElementById("oxBoothUnlockModal");
  if (!modalEl) {
    modalEl = document.createElement("div");
    modalEl.id = "oxBoothUnlockModal";
    modalEl.className = "modal fade";
    modalEl.tabIndex = -1;
    modalEl.innerHTML = `
      <div class="modal-dialog modal-dialog-centered">
        <div class="modal-content border-0 shadow-lg">
          <div class="modal-header bg-dark text-white">
            <h5 class="modal-title fw-bold"><i class="bi bi-shield-lock-fill text-warning me-2"></i>Admin Unlock Required</h5>
            <button type="button" class="btn-close btn-close-white" data-bs-dismiss="modal" aria-label="Close"></button>
          </div>
          <form id="oxBoothUnlockForm" novalidate>
            <div class="modal-body">
              <p class="small text-muted mb-3">
                This voting booth is locked for single-system voting. Enter Organizer credentials to unlock and access Admin controls.
              </p>
              <div id="oxUnlockAlert"></div>
              <div class="mb-3">
                <label for="oxUnlockUser" class="form-label small fw-semibold">Organizer Username</label>
                <input type="text" class="form-control" id="oxUnlockUser" placeholder="e.g. admin" required />
              </div>
              <div class="mb-1">
                <label for="oxUnlockPass" class="form-label small fw-semibold">Password</label>
                <input type="password" class="form-control" id="oxUnlockPass" placeholder="Enter organizer password" required />
              </div>
            </div>
            <div class="modal-footer">
              <button type="button" class="btn btn-outline-secondary btn-sm" data-bs-dismiss="modal">Stay in Booth</button>
              <button type="submit" class="btn btn-warning fw-semibold btn-sm" id="oxUnlockSubmitBtn">
                <i class="bi bi-unlock-fill me-1"></i>Unlock Booth
              </button>
            </div>
          </form>
        </div>
      </div>
    `;
    document.body.appendChild(modalEl);
  }

  const lock = getBoothLock();
  const userInput = document.getElementById("oxUnlockUser");
  const passInput = document.getElementById("oxUnlockPass");
  userInput.value = lock?.adminUsername || "";
  passInput.value = "";
  document.getElementById("oxUnlockAlert").innerHTML = "";

  const modalInstance = bootstrap.Modal.getOrCreateInstance(modalEl);
  const form = document.getElementById("oxBoothUnlockForm");
  form.onsubmit = async (e) => {
    e.preventDefault();
    const u = userInput.value.trim();
    const p = passInput.value;
    if (!u || !p) {
      showAlert("oxUnlockAlert", "Please enter both Organizer username and password.", "warning");
      return;
    }
    const submitBtn = document.getElementById("oxUnlockSubmitBtn");
    submitBtn.disabled = true;
    try {
      await unlockBoothWithCredentials(u, p);
      modalInstance.hide();
      if (redirectToAdmin) {
        window.location.href = resolvePageUrl("dashboards/organization-admin.html");
      } else if (typeof onUnlocked === "function") {
        onUnlocked();
      } else {
        window.location.reload();
      }
    } catch (err) {
      playBeep("error");
      showAlert("oxUnlockAlert", err.message || "Invalid admin credentials.", "danger");
    } finally {
      submitBtn.disabled = false;
    }
  };
  modalInstance.show();
  setTimeout(() => (userInput.value ? passInput : userInput).focus(), 250);
}

function _renderNonBoothLockScreen() {
  if (document.getElementById("oxNonBoothLockOverlay")) return;
  const lock = getBoothLock();
  const overlay = document.createElement("div");
  overlay.id = "oxNonBoothLockOverlay";
  overlay.style.cssText =
    "position:fixed;inset:0;z-index:99999;background:rgba(15,23,42,0.97);color:#f8fafc;display:flex;align-items:center;justify-content:center;padding:24px;";
  overlay.innerHTML = `
    <div class="card border-0 shadow-lg text-dark" style="max-width:460px;width:100%;border-radius:16px;overflow:hidden;">
      <div class="card-header bg-danger text-white py-3 px-4">
        <h5 class="mb-0 fw-bold"><i class="bi bi-lock-fill me-2"></i>Voting Booth Mode Active</h5>
      </div>
      <div class="card-body p-4">
        <p class="small text-muted mb-3">
          This computer is locked in single-system voting mode so voters cannot access Organizer settings, Home, or Live Results mid-election.
        </p>
        <div class="d-grid mb-3">
          <a href="${getLockedKioskUrl()}" class="btn btn-primary fw-semibold">
            <i class="bi bi-camera-video me-1"></i>Return to Voting Booth
          </a>
        </div>
        <hr class="my-3" />
        <div class="small fw-semibold mb-2 text-secondary">Organizer Unlock</div>
        <div id="oxGuardAlert"></div>
        <form id="oxGuardUnlockForm" novalidate>
          <div class="mb-2">
            <input type="text" class="form-control form-control-sm" id="oxGuardUser" placeholder="Organizer username" value="${lock?.adminUsername ? String(lock.adminUsername).replace(/"/g, "&quot;") : ""}" required />
          </div>
          <div class="mb-3">
            <input type="password" class="form-control form-control-sm" id="oxGuardPass" placeholder="Organizer password" required />
          </div>
          <div class="d-grid">
            <button type="submit" class="btn btn-outline-dark btn-sm fw-semibold" id="oxGuardSubmitBtn">
              <i class="bi bi-unlock me-1"></i>Unlock System
            </button>
          </div>
        </form>
      </div>
    </div>
  `;
  document.body.appendChild(overlay);
  document.body.style.overflow = "hidden";

  document.getElementById("oxGuardUnlockForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const u = document.getElementById("oxGuardUser").value.trim();
    const p = document.getElementById("oxGuardPass").value;
    if (!u || !p) {
      showAlert("oxGuardAlert", "Enter Organizer username and password.", "warning");
      return;
    }
    const btn = document.getElementById("oxGuardSubmitBtn");
    btn.disabled = true;
    try {
      await unlockBoothWithCredentials(u, p);
      window.location.reload();
    } catch (err) {
      playBeep("error");
      showAlert("oxGuardAlert", err.message || "Invalid credentials.", "danger");
    } finally {
      btn.disabled = false;
    }
  });
}

function applyBoothLockUI() {
  const locked = isBoothLocked();
  if (!locked) return;

  if (!_isBoothPagePath()) {
    _renderNonBoothLockScreen();
    return;
  }

  // Booth page lockdown: hide Admin/Exit/Results links and lock brand home link
  document.querySelectorAll("a.ox-brand").forEach((brand) => {
    brand.setAttribute("href", "#");
    brand.title = "Booth Locked — Unlock via Admin button";
    brand.addEventListener("click", (e) => {
      e.preventDefault();
      playBeep("lock");
    });
  });

  document.querySelectorAll("a[href]").forEach((a) => {
    const href = (a.getAttribute("href") || "").toLowerCase();
    if (
      href.includes("index.html") ||
      href.includes("login.html") ||
      href.endsWith("/login") ||
      href.endsWith("/admin") ||
      href.includes("results.html") ||
      href.includes("organization-admin.html")
    ) {
      a.classList.add("d-none");
    }
  });

  // Update generic booth unlock button if present
  const lockBtn = document.getElementById("boothLockBtn");
  if (lockBtn) {
    lockBtn.className = "btn btn-danger btn-sm fw-semibold";
    lockBtn.innerHTML = '<i class="bi bi-lock-fill me-1"></i>Booth Locked (Unlock)';
  }
}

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

  _syncSoundToggleButtons();
  applyBoothLockUI();
});