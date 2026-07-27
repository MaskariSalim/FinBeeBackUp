// ============================================================
// FinBee — Core App State & Utility Helpers
// ============================================================

// ---- App State ----
let TOKEN = localStorage.getItem("finbee_token") || null;
let USER_PROFILE = null;
let BUSINESSES_LIST = [];
let ACTIVE_BUSINESS_ID = localStorage.getItem("finbee_active_business_id") || null;
let ACTIVE_BUSINESS = null;

// Chart Instances
let cashFlowChartInstance = null;
let expenseChartInstance = null;
let forecastChartInstance = null;

// Forecast configuration
let activeForecastMonths = 36;

// ---- Conversational Onboarding State ----
let onboardStep = 0;
let onboardAnswers = {};
let totalHistoryMonths = 0;
let currentOnboardHistoryMonth = 1;
let historyMonthsData = [];

// ============================================================
// HELPERS
// ============================================================
function fmt(amount, currency = "") {
    return amount.toLocaleString("en-US", { minimumFractionDigits: 3, maximumFractionDigits: 3 }) + (currency ? " " + currency : "");
}

function esc(str) {
    if (!str) return "";
    return str.replace(/[&<>'"]/g, t => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[t]));
}

function warningLabel(type) {
    return { 
        missing_invoice: "Missing Documentation", 
        abnormal_spending: "Abnormal Expenditure", 
        category_validation: "Classification Mismatch", 
        price_variance_anomaly: "ML Price Deviation" 
    }[type] || "Compliance Flag";
}

function authHeaders() {
    return { "Content-Type": "application/json", "Authorization": `Bearer ${TOKEN}` };
}

function formatErrorMessage(detail) {
    if (!detail) return "An error occurred.";
    if (Array.isArray(detail)) {
        return detail.map(err => {
            let msg = err.msg || "Invalid input";
            msg = msg.replace(/^Value error,\s*/g, "");
            return msg;
        }).join(" | ");
    }
    return detail;
}

async function apiAuth(method, path, body) {
    try {
        const opts = { method, headers: authHeaders() };
        if (body) opts.body = JSON.stringify(body);
        
        // Inject business_id query parameter automatically if not present in path
        let targetPath = path;
        if (ACTIVE_BUSINESS_ID && !path.includes("business_id=")) {
            const separator = path.includes("?") ? "&" : "?";
            targetPath = `${path}${separator}business_id=${ACTIVE_BUSINESS_ID}`;
        }

        const res = await fetch(targetPath, opts);
        if (res.status === 401) { logout(); return null; }
        if (res.status === 204) return true;
        const json = await res.json();
        if (!res.ok) { showToast(formatErrorMessage(json.detail), true); return null; }
        return json;
    } catch (e) { showToast("Network error. Is the server running?", true); return null; }
}

async function api(method, path, body) {
    try {
        const opts = { method, headers: { "Content-Type": "application/json" } };
        if (body) opts.body = JSON.stringify(body);
        const res = await fetch(path, opts);
        const json = await res.json();
        if (!res.ok) { showToast(formatErrorMessage(json.detail), true); return null; }
        return json;
    } catch (e) { showToast("Network error.", true); return null; }
}

async function loadUserProfile() {
    USER_PROFILE = await apiAuth("GET", "/api/auth/me");
}

function showToast(msg, isError = false) {
    const t = document.getElementById("toast");
    if (!t) return;
    t.textContent = msg;
    t.className = "toast" + (isError ? " error" : "");
    t.classList.add("show");
    setTimeout(() => t.classList.remove("show"), 3500);
}

// ============================================================
// THEME PREFERENCES (Light / Dark / System)
// ============================================================
function applyThemePreference() {
    const theme = localStorage.getItem("finbee_theme") || "light";
    const isDark = theme === "dark" || (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
    if (isDark) {
        document.documentElement.classList.add("dark-theme");
    } else {
        document.documentElement.classList.remove("dark-theme");
    }
    
    // Sync UI buttons if we are on the My Account tab page
    const btnLight = document.getElementById("theme-btn-light");
    const btnDark = document.getElementById("theme-btn-dark");
    const btnSystem = document.getElementById("theme-btn-system");
    
    if (btnLight && btnDark && btnSystem) {
        btnLight.classList.remove("active");
        btnDark.classList.remove("active");
        btnSystem.classList.remove("active");
        
        btnLight.querySelector(".active-indicator").style.display = "none";
        btnDark.querySelector(".active-indicator").style.display = "none";
        btnSystem.querySelector(".active-indicator").style.display = "none";
        
        if (theme === "light") {
            btnLight.classList.add("active");
            btnLight.querySelector(".active-indicator").style.display = "block";
        } else if (theme === "dark") {
            btnDark.classList.add("active");
            btnDark.querySelector(".active-indicator").style.display = "block";
        } else {
            btnSystem.classList.add("active");
            btnSystem.querySelector(".active-indicator").style.display = "block";
        }
    }
}

function setThemePreference(theme) {
    localStorage.setItem("finbee_theme", theme);
    applyThemePreference();
    showToast(`Theme changed to: ${theme === "system" ? "System Default" : theme.charAt(0).toUpperCase() + theme.slice(1)}`);
}

// Watch for system theme changes
window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if (localStorage.getItem("finbee_theme") === "system") {
        applyThemePreference();
    }
});

// Run immediately to prevent style flashes
applyThemePreference();

document.addEventListener("DOMContentLoaded", () => {
    applyThemePreference();
});
