// ============================================================
// FinSmart Phase 4 — Intelligent Financial Operating System
// ============================================================

// ---- App State ----
let TOKEN = localStorage.getItem("finsmart_token") || null;
let USER_PROFILE = null;
let BUSINESSES_LIST = [];
let ACTIVE_BUSINESS_ID = localStorage.getItem("finsmart_active_business_id") || null;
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
document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("current-date").textContent = new Date().toLocaleDateString("en-US", { 
        weekday: "long", year: "numeric", month: "long", day: "numeric" 
    });

    setupAuthForms();
    setupTabs();
    setupTransactionForm();
    setupOCR();
    setupForecasting();
    setupVoiceNLP();
    setupTeammates();
    setupReports();
    setupMultiBusiness();
    setupAIChat();

    document.getElementById("logout-btn").addEventListener("click", logout);

    if (TOKEN) {
        verifyAndEnterApp();
    }
});

// ============================================================
// AUTH & INITIALIZATION
// ============================================================
function setupAuthForms() {
    document.getElementById("goto-register").addEventListener("click", e => { e.preventDefault(); toggleAuthPanel("register"); });
    document.getElementById("goto-login").addEventListener("click", e => { e.preventDefault(); toggleAuthPanel("login"); });

    document.getElementById("login-form").addEventListener("submit", async e => {
        e.preventDefault();
        const btn = document.getElementById("login-btn");
        btn.textContent = "Signing in..."; btn.disabled = true;
        const res = await api("POST", "/api/auth/login", {
            username: document.getElementById("login-username").value,
            password: document.getElementById("login-password").value
        });
        btn.textContent = "Sign In"; btn.disabled = false;
        if (res && res.access_token) {
            TOKEN = res.access_token;
            localStorage.setItem("finsmart_token", TOKEN);
            verifyAndEnterApp();
        }
    });

    document.getElementById("register-form").addEventListener("submit", async e => {
        e.preventDefault();
        const btn = document.getElementById("reg-btn");
        btn.textContent = "Creating..."; btn.disabled = true;
        const res = await api("POST", "/api/auth/register", {
            username: document.getElementById("reg-username").value,
            email: document.getElementById("reg-email").value,
            password: document.getElementById("reg-password").value,
            country: document.getElementById("reg-country").value
        });
        btn.textContent = "Create Account"; btn.disabled = false;
        if (res && res.id) {
            const loginRes = await api("POST", "/api/auth/login", {
                username: document.getElementById("reg-username").value,
                password: document.getElementById("reg-password").value
            });
            if (loginRes && loginRes.access_token) {
                TOKEN = loginRes.access_token;
                localStorage.setItem("finsmart_token", TOKEN);
                await loadUserProfile();
                startOnboarding();
            }
        }
    });
}

function toggleAuthPanel(panel) {
    document.getElementById("login-form-wrap").style.display = panel === "login" ? "block" : "none";
    document.getElementById("register-form-wrap").style.display = panel === "register" ? "block" : "none";
}

async function verifyAndEnterApp() {
    const profile = await apiAuth("GET", "/api/auth/me");
    if (!profile || !profile.id) {
        TOKEN = null; localStorage.removeItem("finsmart_token");
        document.getElementById("auth-overlay").style.display = "flex";
        return;
    }
    USER_PROFILE = profile;
    if (!profile.onboarding_complete) {
        document.getElementById("auth-overlay").style.display = "none";
        startOnboarding();
    } else {
        await loadBusinesses();
        enterApp();
    }
}

function enterApp() {
    document.getElementById("auth-overlay").style.display = "none";
    document.getElementById("onboard-overlay").style.display = "none";
    document.getElementById("app-container").style.display = "flex";
    applyUserProfile();
    initApp();
}

function applyUserProfile() {
    if (!USER_PROFILE || !ACTIVE_BUSINESS) return;
    const countryFlags = { Oman: "🇴🇲", UAE: "🇦🇪", KSA: "🇸🇦", Bahrain: "🇧🇭", Qatar: "🇶🇦", Kuwait: "🇰🇼" };
    const vatRates = { Oman: 5, UAE: 5, KSA: 15, Bahrain: 10, Qatar: 5, Kuwait: 5 };
    const flag = countryFlags[ACTIVE_BUSINESS.country] || "🏢";
    
    document.getElementById("user-flag").textContent = flag;
    document.getElementById("user-display-name").textContent = ACTIVE_BUSINESS.name;
    
    const roleBadge = ACTIVE_BUSINESS.active_role || "Owner";
    document.getElementById("user-display-country").textContent = `${ACTIVE_BUSINESS.country} — ${roleBadge}`;
    document.getElementById("sidebar-country-label").textContent = `${ACTIVE_BUSINESS.country} Platform`;
    document.getElementById("currency-label").textContent = ACTIVE_BUSINESS.currency;
    document.getElementById("vat-rate-label").textContent = `${vatRates[ACTIVE_BUSINESS.country] || 5}% VAT`;
    
    document.querySelectorAll(".cur-label").forEach(el => el.textContent = ACTIVE_BUSINESS.currency);
    document.querySelectorAll(".vat-pct-label").forEach(el => el.textContent = vatRates[ACTIVE_BUSINESS.country] || 5);
    updateVatCalculation();
    
    const rulesByCountry = {
        Oman: "Standard VAT Rate: 5% | Mandatory Threshold: 38,500 OMR",
        UAE: "Standard VAT Rate: 5% | Mandatory Threshold: 375,000 AED",
        KSA: "Standard VAT Rate: 15% | Mandatory Threshold: 375,000 SAR",
        Bahrain: "Standard VAT Rate: 10% | Mandatory Threshold: 37,500 BHD",
        Qatar: "Standard VAT Rate: 5% | Mandatory Threshold: 365,000 QAR",
        Kuwait: "Standard VAT Rate: 5% | Mandatory Threshold: 30,000 KWD"
    };
    
    document.getElementById("vat-tab-subtitle").textContent = rulesByCountry[ACTIVE_BUSINESS.country] || "";
    document.getElementById("tax-rules-list").innerHTML = `
        <li><strong>Standard Rate:</strong> ${vatRates[ACTIVE_BUSINESS.country] || 5}% VAT on taxable goods and services.</li>
        <li><strong>Formula:</strong> Inclusive VAT = Amount × <code>${vatRates[ACTIVE_BUSINESS.country] || 5} / (100 + ${vatRates[ACTIVE_BUSINESS.country] || 5})</code></li>
        <li><strong>Mandatory Registration:</strong> ${rulesByCountry[ACTIVE_BUSINESS.country]?.split('Threshold: ')[1] || '—'} annual turnover.</li>
        <li><strong>Filing:</strong> VAT returns must be filed quarterly with your national Tax Authority.</li>`;
}

function logout() {
    TOKEN = null; USER_PROFILE = null;
    localStorage.removeItem("finsmart_token");
    localStorage.removeItem("finsmart_active_business_id");
    document.getElementById("app-container").style.display = "none";
    document.getElementById("auth-overlay").style.display = "flex";
    toggleAuthPanel("login");
}

// ============================================================
// DYNAMIC CONVERSATIONAL HISTORICAL ONBOARDING
// ============================================================
function startOnboarding() {
    onboardStep = 0;
    onboardAnswers = {};
    historyMonthsData = [];
    currentOnboardHistoryMonth = 1;
    
    document.getElementById("onboard-overlay").style.display = "flex";
    document.getElementById("onboard-chat-body").innerHTML = "";
    
    pushBotMessage(`Welcome to FinSmart! 🌿 I'm your conversational financial setup assistant. Let's configure your company profile. First, what is your company's name?`);
    document.getElementById("onboard-answer").placeholder = "e.g. Al Noor Logistics";
    document.getElementById("onboard-answer").focus();

    document.getElementById("onboard-send-btn").onclick = handleOnboardAnswer;
    document.getElementById("onboard-answer").onkeydown = e => { if (e.key === "Enter") handleOnboardAnswer(); };
}

function pushBotMessage(text) {
    const div = document.createElement("div");
    div.className = "chat-bubble bot";
    div.innerHTML = text.replace(/\n/g, "<br>");
    const body = document.getElementById("onboard-chat-body");
    body.appendChild(div);
    body.scrollTop = body.scrollHeight;
}

function pushUserMessage(text) {
    const div = document.createElement("div");
    div.className = "chat-bubble user";
    div.textContent = text;
    const body = document.getElementById("onboard-chat-body");
    body.appendChild(div);
    body.scrollTop = body.scrollHeight;
}

function handleOnboardAnswer() {
    const input = document.getElementById("onboard-answer");
    const val = input.value.trim();
    if (!val) return;
    pushUserMessage(val);
    input.value = "";

    processOnboardStep(val);
}

async function processOnboardStep(answer) {
    const cur = USER_PROFILE?.currency || "OMR";
    
    if (onboardStep === 0) {
        onboardAnswers["company_name"] = answer;
        onboardStep = 1;
        pushBotMessage(`Great name! What industry do you operate in?`);
        document.getElementById("onboard-answer").placeholder = "e.g. E-commerce, Retail, Consulting";
    } 
    else if (onboardStep === 1) {
        onboardAnswers["industry"] = answer;
        onboardStep = 2;
        pushBotMessage(`What is your current bank/cash balance? (Enter a number in ${cur})`);
        document.getElementById("onboard-answer").placeholder = "e.g. 15000";
    } 
    else if (onboardStep === 2) {
        const num = parseFloat(answer);
        if (isNaN(num)) {
            pushBotMessage(`Please enter a valid number for cash balance.`);
            return;
        }
        onboardAnswers["starting_cash"] = num;
        onboardStep = 3;
        pushBotMessage(`Are you currently registered for VAT? (Yes or No)`);
        document.getElementById("onboard-answer").placeholder = "e.g. Yes";
    } 
    else if (onboardStep === 3) {
        const isVat = answer.toLowerCase().startsWith("y") || answer.includes("نعم");
        onboardAnswers["vat_registered"] = isVat;
        
        if (isVat) {
            onboardStep = 4;
            pushBotMessage(`What is your VAT Registration Number? (or type Skip)`);
            document.getElementById("onboard-answer").placeholder = "e.g. OM1029384756";
        } else {
            onboardAnswers["vat_number"] = null;
            onboardStep = 5;
            pushBotMessage(`Got it. How many months ago was your company founded?`);
            document.getElementById("onboard-answer").placeholder = "e.g. 18";
        }
    } 
    else if (onboardStep === 4) {
        onboardAnswers["vat_number"] = answer.toLowerCase() === "skip" ? null : answer;
        onboardStep = 5;
        pushBotMessage(`Thanks. How many months ago was your company founded?`);
        document.getElementById("onboard-answer").placeholder = "e.g. 12";
    } 
    else if (onboardStep === 5) {
        const months = parseInt(answer);
        if (isNaN(months) || months < 0) {
            pushBotMessage(`Please enter a valid number of months.`);
            return;
        }
        totalHistoryMonths = months;
        onboardAnswers["months_founded"] = months;

        if (months === 0) {
            finishOnboarding();
        } else {
            onboardStep = 6;
            currentOnboardHistoryMonth = 1;
            
            const targetLoop = Math.min(months, 6);
            pushBotMessage(`Perfect! Let's build a friendly baseline of your company's performance. Since you have ${months} months of history, we will enter the details for the last ${targetLoop} months to configure your baseline.\n\nLet's start with **Month 1** (the most recent month):\nWhat was your approximate revenue/sales? (Type 'none' or a number like 2400)`);
            document.getElementById("onboard-answer").placeholder = "e.g. 2400";
        }
    } 
    else if (onboardStep === 6) {
        const rev = answer.toLowerCase() === "none" ? 0.0 : (parseFloat(answer) || 0.0);
        historyMonthsData.push({ month: currentOnboardHistoryMonth, revenue: rev, expense: 0.0 });
        
        onboardStep = 7;
        pushBotMessage(`Month ${currentOnboardHistoryMonth}: And what were your approximate total costs/expenses for this month? (Type 'none' or a number like 1100)`);
        document.getElementById("onboard-answer").placeholder = "e.g. 1100";
    } 
    else if (onboardStep === 7) {
        const exp = answer.toLowerCase() === "none" ? 0.0 : (parseFloat(answer) || 0.0);
        historyMonthsData[historyMonthsData.length - 1].expense = exp;
        
        const targetLoop = Math.min(totalHistoryMonths, 6);
if (currentOnboardHistoryMonth < targetLoop) {
            currentOnboardHistoryMonth++;
            onboardStep = 6;
            pushBotMessage(`Got it. Let's move to **Month ${currentOnboardHistoryMonth}**:\nWhat was your approximate sales revenue?`);
            document.getElementById("onboard-answer").placeholder = "e.g. 2500";
        } 
else {
            finishOnboarding();
        }
    }


else if (onboardStep === 7) {
        const exp = answer.toLowerCase() === "none" ? 0.0 : (parseFloat(answer) || 0.0);
        historyMonthsData[historyMonthsData.length - 1].expense = exp;
        
        const targetLoop = Math.min(totalHistoryMonths, 6);
        if (currentOnboardHistoryMonth < targetLoop) {
            currentOnboardHistoryMonth++;
            onboardStep = 6;
            pushBotMessage(`Got it. Let's move to **Month ${currentOnboardHistoryMonth}**:\nWhat was your approximate sales revenue?`);
            document.getElementById("onboard-answer").placeholder = "e.g. 2500";
        } else {
            finishOnboarding();
        }
    }
async function finishOnboarding() {
    pushBotMessage("Excellent work! Saving your company details and initializing your AI engines...");
    
    const onboardPayload = {
        starting_cash: onboardAnswers["starting_cash"] || 10000.0,
        industry: onboardAnswers["industry"] || "General",
        vat_registered: onboardAnswers["vat_registered"],
        vat_number: onboardAnswers["vat_number"],
        income_sources: "Primary Business Sales",
        major_expenses: "Rent, Salaries, Inventory",
        monthly_budget: (onboardAnswers["starting_cash"] * 0.15) || 2000.0,
        months_founded: onboardAnswers["months_founded"] || 1
    };

    const res = await apiAuth("POST", "/api/auth/onboard", onboardPayload);
    if (!res) {
        pushBotMessage("Error saving profile. Please check connection and retry.");
        return;
    }
    
    USER_PROFILE = res;
    await loadBusinesses();
    
    const biz = BUSINESSES_LIST[0];
    if (biz) {
        ACTIVE_BUSINESS_ID = biz.id.toString();
        localStorage.setItem("finsmart_active_business_id", ACTIVE_BUSINESS_ID);
        ACTIVE_BUSINESS = biz;
        
        if (onboardAnswers["company_name"]) {
            await apiAuth("POST", "/api/businesses", {
                name: onboardAnswers["company_name"],
                industry: onboardPayload.industry,
                country: USER_PROFILE.country,
                currency: USER_PROFILE.currency,
                starting_cash: onboardPayload.starting_cash,
                monthly_budget: onboardPayload.monthly_budget,
                vat_registered: onboardPayload.vat_registered,
                vat_number: onboardPayload.vat_number,
                months_founded: onboardPayload.months_founded
            });
            await loadBusinesses();
        }
        
        const activeBiz = BUSINESSES_LIST.find(b => b.name === onboardAnswers["company_name"]) || BUSINESSES_LIST[0];
        ACTIVE_BUSINESS = activeBiz;
        ACTIVE_BUSINESS_ID = activeBiz.id.toString();
        localStorage.setItem("finsmart_active_business_id", ACTIVE_BUSINESS_ID);

        pushBotMessage(`Generating ${historyMonthsData.length * 2} historical records...`);
        
        for (let i = 0; i < historyMonthsData.length; i++) {
            const mData = historyMonthsData[i];
            const monthsAgo = mData.month;
            const date = new Date();
            date.setMonth(date.getMonth() - monthsAgo);
            
            if (mData.revenue > 0) {
                await apiAuth("POST", `/api/transactions?business_id=${ACTIVE_BUSINESS_ID}`, {
                    title: `Conversational History Revenue Month ${monthsAgo}`,
                    amount: mData.revenue,
                    transaction_type: "income",
                    category: "Sales",
                    vat_applicable: onboardAnswers["vat_registered"],
                    invoice_attached: true,
                    partner_name: "Historical Clients",
                    reference_number: `HIST-IN-${monthsAgo}`,
                    payment_method: "Bank Transfer",
                    status: "Paid",
                    description: "Setup baseline statement entry",
                    created_at: date.toISOString()
                });
            }
            
            if (mData.expense > 0) {
                await apiAuth("POST", `/api/transactions?business_id=${ACTIVE_BUSINESS_ID}`, {
                    title: `Conversational History Cost Month ${monthsAgo}`,
                    amount: mData.expense,
                    transaction_type: "expense",
                    category: "COGS",
                    vat_applicable: onboardAnswers["vat_registered"],
                    invoice_attached: true,
                    partner_name: "Historical Vendors",
                    reference_number: `HIST-EX-${monthsAgo}`,
                    payment_method: "Bank Transfer",
                    status: "Paid",
                    description: "Setup baseline statement entry",
                    created_at: date.toISOString()
                });
            }
        }
    }
    
    pushBotMessage(`Setup complete! Welcome to FinSmart, ${res.username}. Entering dashboard... 🚀`);
    setTimeout(() => enterApp(), 1500);
}

// ============================================================
// MULTI-BUSINESS PROFILE MANAGEMENT
// ============================================================
async function loadBusinesses() {
    const list = await apiAuth("GET", "/api/businesses");
    if (list && list.length > 0) {
        BUSINESSES_LIST = list;
        
        const ids = list.map(b => b.id.toString());
        if (!ACTIVE_BUSINESS_ID || !ids.includes(ACTIVE_BUSINESS_ID)) {
            ACTIVE_BUSINESS_ID = list[0].id.toString();
            localStorage.setItem("finsmart_active_business_id", ACTIVE_BUSINESS_ID);
        }
        
        ACTIVE_BUSINESS = list.find(b => b.id.toString() === ACTIVE_BUSINESS_ID);
    }
}

function setupMultiBusiness() {
    const select = document.getElementById("business-switcher");
    if (!select) return;
    select.addEventListener("change", async () => {
        ACTIVE_BUSINESS_ID = select.value;
        localStorage.setItem("finsmart_active_business_id", ACTIVE_BUSINESS_ID);
        ACTIVE_BUSINESS = BUSINESSES_LIST.find(b => b.id.toString() === ACTIVE_BUSINESS_ID);
        
        applyUserProfile();
        showToast(`Switched to: ${ACTIVE_BUSINESS.name}`);
        
        const activeTab = document.querySelector(".nav-item.active").getAttribute("data-tab");
        if (activeTab === "dashboard-tab") refreshDashboard();
        else if (activeTab === "transactions-tab") loadTransactions();
        else if (activeTab === "vat-tab") refreshVatTab();
        else if (activeTab === "audit-tab") loadAuditLogs();
        else if (activeTab === "forecast-tab") runForecast();
        else if (activeTab === "team-tab") loadTeammates();
        else if (activeTab === "reports-tab") loadReportsTab();
    });

    const createBtn = document.getElementById("create-biz-btn");
    const overlay = document.getElementById("create-biz-overlay");
    const cancelBtn = document.getElementById("cb-cancel-btn");
    const form = document.getElementById("create-biz-form");

    if (createBtn) createBtn.addEventListener("click", () => overlay.style.display = "flex");
    if (cancelBtn) cancelBtn.addEventListener("click", () => overlay.style.display = "none");

    const cbVat = document.getElementById("cb-vat");
    if (cbVat) {
        cbVat.addEventListener("change", e => {
            document.getElementById("cb-vat-number-wrap").style.display = e.target.checked ? "block" : "none";
        });
    }

    if (form) {
        form.addEventListener("submit", async e => {
            e.preventDefault();
            const payload = {
                name: document.getElementById("cb-name").value,
                industry: document.getElementById("cb-industry").value,
                country: document.getElementById("cb-country").value,
                currency: document.getElementById("cb-country").value === "Oman" ? "OMR" : 
                          document.getElementById("cb-country").value === "UAE" ? "AED" : 
                          document.getElementById("cb-country").value === "KSA" ? "SAR" : 
                          document.getElementById("cb-country").value === "Bahrain" ? "BHD" : 
                          document.getElementById("cb-country").value === "Qatar" ? "QAR" : "KWD",
                starting_cash: parseFloat(document.getElementById("cb-cash").value) || 10000.0,
                monthly_budget: parseFloat(document.getElementById("cb-budget").value) || 0.0,
                vat_registered: document.getElementById("cb-vat").checked,
                vat_number: document.getElementById("cb-vat-number").value || null,
                months_founded: parseInt(document.getElementById("cb-months").value) || 1
            };

            const res = await apiAuth("POST", "/api/businesses", payload);
            if (res && res.id) {
                showToast("Company created successfully!");
                overlay.style.display = "none";
                form.reset();
                
                ACTIVE_BUSINESS_ID = res.id.toString();
                localStorage.setItem("finsmart_active_business_id", ACTIVE_BUSINESS_ID);
                
                await loadBusinesses();
                applyUserProfile();
                populateBusinessSwitcher();
                
                await refreshDashboard();
            }
        });
    }
}

function populateBusinessSwitcher() {
    const select = document.getElementById("business-switcher");
    if (!select) return;
    select.innerHTML = "";
    BUSINESSES_LIST.forEach(b => {
        const opt = document.createElement("option");
        opt.value = b.id;
        opt.textContent = b.name;
        if (b.id.toString() === ACTIVE_BUSINESS_ID) {
            opt.selected = true;
        }
        select.appendChild(opt);
    });
}
document.getElementById("draft-category").value = draft.category;

    const confirmBtn = document.getElementById("draft-confirm-btn");
    const cancelBtn = document.getElementById("draft-cancel-btn");

    confirmBtn.onclick = async () => {
        const payload = {
            title: document.getElementById("draft-title").value,
            amount: parseFloat(document.getElementById("draft-amount").value),
            transaction_type: draft.transaction_type,
            category: document.getElementById("draft-category").value,
            partner_name: document.getElementById("draft-partner").value,
            payment_method: draft.payment_method,
            status: "Paid",
            vat_applicable: draft.vat_applicable,
            invoice_attached: false
        };

        const res = await apiAuth("POST", `/api/transactions?business_id=${ACTIVE_BUSINESS_ID}`, payload);
        if (res && res.id) {
            showToast("AI recorded transaction successfully!");
            card.style.display = "none";
            await loadTransactions();
            await refreshDashboard();
        }
    };

    cancelBtn.onclick = () => {
        card.style.display = "none";
        showToast("Draft discarded.");
    };

// ============================================================
// TRANSACTIONS & CSV STATEMENT IMPORT
// ============================================================
async function loadTransactions() {
    const txs = await apiAuth("GET", `/api/transactions?business_id=${ACTIVE_BUSINESS_ID}`);
    if (!txs) return;
    const tbody = document.getElementById("transactions-table-body");
    if (txs.length === 0) { 
        tbody.innerHTML = `<tr><td colspan="10" class="empty-state">No transactions yet. Add one using the form on the left.</td></tr>`; 
        return; 
    }
    
    tbody.innerHTML = "";
    txs.forEach(tx => {
        const cur = ACTIVE_BUSINESS?.currency || "";
        const tr = document.createElement("tr");
        tr.innerHTML = `
            <td>${new Date(tx.created_at).toLocaleDateString("en-US",{month:"short",day:"numeric"})}</td>
            <td><strong>${esc(tx.title)}</strong><br><small style="color:var(--text-muted)">${esc(tx.partner_name)}</small></td>
            <td><small>${tx.reference_number || "—"}</small></td>
            <td><span class="type-badge ${tx.transaction_type}">${tx.transaction_type}</span></td>
            <td>${fmt(tx.amount, cur)}</td>
            <td>${tx.vat_applicable ? fmt(tx.vat_amount, cur) : "—"}</td>
            <td><small>${tx.payment_method}</small></td>
            <td style="color:${tx.status==="Paid"?"var(--color-profit)":"var(--color-margin)"}; font-weight:600; font-size:0.8rem">${tx.status}</td>
            <td style="font-size:0.85rem">${tx.invoice_attached ? "✓" : '<span style="color:var(--color-warning)">✗</span>'}</td>
            <td><button class="delete-btn" onclick="deleteTransaction(${tx.id})">🗑</button></td>`;
        tbody.appendChild(tr);
    });
}

function setupTransactionForm() {
    const amountEl = document.getElementById("amount");
    const vatModeEl = document.getElementById("vat_mode");
    const vatApplicableEl = document.getElementById("vat_applicable");
    
    if (amountEl && vatModeEl && vatApplicableEl) {
        amountEl.addEventListener("input", updateVatCalculation);
        vatModeEl.addEventListener("change", updateVatCalculation);
        vatApplicableEl.addEventListener("change", updateVatCalculation);
    }

    document.getElementById("transaction-form").addEventListener("submit", async e => {
        e.preventDefault();
        const calculatedTotal = updateVatCalculation();
        const payload = {
            title: document.getElementById("title").value,
            amount: calculatedTotal > 0 ? calculatedTotal : parseFloat(document.getElementById("amount").value || 0),
            transaction_type: document.getElementById("transaction_type").value,
            category: document.getElementById("category").value,
            partner_name: document.getElementById("partner_name").value,
            reference_number: document.getElementById("reference_number").value || null,
            payment_method: document.getElementById("payment_method").value,
            status: document.getElementById("status").value,
            description: document.getElementById("description").value || null,
            vat_applicable: document.getElementById("vat_applicable").checked,
            invoice_attached: document.getElementById("invoice_attached").checked
        };
        const res = await apiAuth("POST", `/api/transactions?business_id=${ACTIVE_BUSINESS_ID}`, payload);
        if (res && res.id) {
            showToast("Transaction saved successfully!");
            document.getElementById("transaction-form").reset();
            updateVatCalculation(); // Reset calculator values
            await loadTransactions();
            await refreshDashboard();
        }
    });

    // CSV Batch Import configuration
    const csvFileInput = document.getElementById("csv-file-input");
    const csvUploadBtn = document.getElementById("csv-upload-btn");
    const statusText = document.getElementById("csv-import-status");

    csvFileInput.addEventListener("change", () => {
        if (csvFileInput.files[0]) {
            csvUploadBtn.disabled = false;
            statusText.textContent = `Selected: ${csvFileInput.files[0].name}`;
        }
    });

    csvUploadBtn.addEventListener("click", async () => {
        const file = csvFileInput.files[0];
        if (!file) return;

        csvUploadBtn.textContent = "Importing...";
        csvUploadBtn.disabled = true;

        const formData = new FormData();
        formData.append("file", file);

        try {
            const res = await fetch(`/api/ai/import?business_id=${ACTIVE_BUSINESS_ID}`, {
                method: "POST",
                headers: { "Authorization": `Bearer ${TOKEN}` },
                body: formData
            });
            const data = await res.json();
            if (res.ok) {
                showToast(`Successfully imported ${data.imported} transactions!`);
                statusText.textContent = `Import complete: ${data.imported} added.`;
                csvFileInput.value = "";
                await loadTransactions();
                await refreshDashboard();
            } else {
                showToast(data.detail || "Error batch importing CSV.", true);
                statusText.textContent = "Import failed.";
            }
        } catch (err) {
            showToast("Network error uploading statement.", true);
        }
        csvUploadBtn.textContent = "Import";
    });
}

async function deleteTransaction(id) {
    if (!confirm("Delete this transaction? This action cannot be undone.")) return;
    const res = await fetch(`/api/transactions/${id}?business_id=${ACTIVE_BUSINESS_ID}`, { 
        method: "DELETE", headers: authHeaders() 
    });
    if (res.ok) { 
        showToast("Transaction deleted."); 
        await loadTransactions(); 
        await refreshDashboard(); 
    }
    else {
        // Enforce 403 blocks for staff
        const data = await res.json();
        showToast(data.detail || "Error deleting transaction.", true);
    }
}

// ============================================================
// VAT COMPLIANCE
// ============================================================
async function refreshVatTab() {
    const [vat, summary] = await Promise.all([
        apiAuth("GET", `/api/tax/summary?business_id=${ACTIVE_BUSINESS_ID}`), 
        apiAuth("GET", `/api/summary?business_id=${ACTIVE_BUSINESS_ID}`)
    ]);
    if (!vat || !summary) return;
    const cur = vat.currency;
    
    document.getElementById("vat-output").textContent = fmt(vat.output_vat, cur);
    document.getElementById("vat-input").textContent = fmt(vat.input_vat, cur);
    
    const netEl = document.getElementById("vat-net");
    netEl.textContent = fmt(Math.abs(vat.net_vat_payable), cur);
    netEl.className = vat.net_vat_payable > 0 ? "amount net-vat payable" : "amount net-vat";
    
    const pct = Math.min((summary.gross_revenue / vat.threshold_limit) * 100, 100);
    document.getElementById("vat-progress-bar").style.width = pct + "%";
    document.getElementById("vat-progress-current").textContent = `Turnover: ${fmt(summary.gross_revenue, cur)}`;
    document.getElementById("vat-threshold-label").textContent = `Threshold: ${fmt(vat.threshold_limit, cur)}`;
    
    const alertEl = document.getElementById("vat-threshold-alert");
    if (vat.threshold_reached) {
        alertEl.className = "alert-box required";
        alertEl.innerHTML = `<strong>⚠️ MANDATORY REGISTRATION REQUIRED</strong> — Your turnover (${fmt(summary.gross_revenue, cur)}) has exceeded the registration threshold of ${fmt(vat.threshold_limit, cur)}. Register with your national Tax Authority immediately.`;
    } else {
        alertEl.className = "alert-box ok";
        alertEl.innerHTML = `<strong>✓ Voluntary / Below Threshold</strong> — Your current turnover (${fmt(summary.gross_revenue, cur)}) is below the mandatory threshold of ${fmt(vat.threshold_limit, cur)}.`;
    }
}

// ============================================================
// AUDIT LOGS
// ============================================================
async function loadAuditLogs() {
    const flags = await apiAuth("GET", `/api/audit/flags?business_id=${ACTIVE_BUSINESS_ID}`);
    if (!flags) return;
    const tbody = document.getElementById("audit-table-body");
    if (flags.length === 0) { tbody.innerHTML = `<tr><td colspan="6" class="empty-state">No compliance issues detected.</td></tr>`; return; }
    tbody.innerHTML = "";
    flags.forEach(f => {
        const severityMap = { missing_invoice: ["Medium","purchase"], abnormal_spending: ["Medium","purchase"], category_validation: ["High","expense"], price_variance_anomaly: ["High","expense"] };
        const [sev, cls] = severityMap[f.warning_type] || ["Low","operational"];
        const actionMap = { missing_invoice: "Attach a valid tax invoice for this transaction.", abnormal_spending: "Review amount — possible duplicate or budget overrun.", category_validation: "Edit the transaction category to match its description.", price_variance_anomaly: "Verify price with vendor contract — significant deviation from ML learned historical price." };
        const tr = document.createElement("tr");
        tr.innerHTML = `
            <td>${new Date(f.created_at).toLocaleString("en-US",{month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"})}</td>
            <td>#${f.transaction_id}</td>
            <td><span class="type-badge">${warningLabel(f.warning_type)}</span></td>
            <td style="font-size:0.8rem; max-width:260px">${esc(f.message)}</td>
            <td><span class="type-badge ${cls}">${sev}</span></td>
            <td style="font-size:0.8rem; font-weight:600">${actionMap[f.warning_type] || "—"}</td>`;
        tbody.appendChild(tr);
    });
}

// ============================================================
// FORECASTING
// ============================================================
function setupForecasting() {
    ["staff","rent","revenue","marketing"].forEach(id => {
        const slider = document.getElementById(`sl-${id}`);
        const label = document.getElementById(`sl-${id}-val`);
        slider.addEventListener("input", () => {
            if (id === "rent" || id === "revenue") label.textContent = (slider.value > 0 ? "+" : "") + slider.value + "%";
            else label.textContent = slider.value;
            runForecast();
        });
    });

    // Forecast timeline selectors: 1 Year, 3 Years, 5 Years
    document.querySelectorAll(".timeline-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            document.querySelectorAll(".timeline-btn").forEach(b => b.classList.remove("active"));
            btn.classList.add("active");
            activeForecastMonths = parseInt(btn.getAttribute("data-months"));
            runForecast();
        });
    });
}

async function runForecast() {
    const staff = parseFloat(document.getElementById("sl-staff").value);
    const rent = parseFloat(document.getElementById("sl-rent").value);
    const revenue = parseFloat(document.getElementById("sl-revenue").value);
    const marketing = parseFloat(document.getElementById("sl-marketing").value);

    // Call backend AI forecasting endpoint
    const res = await apiAuth("GET", `/api/ai/forecast?business_id=${ACTIVE_BUSINESS_ID}&months=${activeForecastMonths}&staff=${staff}&rent=${rent}&revenue=${revenue}&marketing=${marketing}`);
    if (!res) return;

    const cur = res.currency;
    document.getElementById("fc-burn").textContent = fmt(res.projected_burn_rate, cur) + "/mo";
    document.getElementById("fc-revenue").textContent = fmt(res.projected_revenue, cur) + "/mo";
    document.getElementById("fc-runway").textContent = res.projected_runway >= 999 ? "∞ Months" : res.projected_runway.toFixed(1) + " Months";

    // Chart.js render
    const monthsLabels = res.monthly_projections.map(p => p.month);
    const cashPoints = res.monthly_projections.map(p => p.cash);

    document.getElementById("forecast-warning").style.display = res.shortfall_projected ? "block" : "none";

    const fcCtx = document.getElementById("forecastChart").getContext("2d");
    if (forecastChartInstance) forecastChartInstance.destroy();
    forecastChartInstance = new Chart(fcCtx, {
        type: "line",
        data: {
            labels: monthsLabels,
            datasets: [{
                label: `Projected Cash (${cur})`,
                data: cashPoints,
                borderColor: "#7c3aed",
                backgroundColor: "rgba(124, 58, 237, 0.08)",
                fill: true,
                tension: 0.35,
                pointBackgroundColor: "#7c3aed",
                pointRadius: monthsLabels.length > 20 ? 1 : 4
            }]
        },
        options: { 
            responsive: true, 
            maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: { 
                x: { grid: { color: "rgba(0,0,0,0.03)" }, ticks: { color: "#6e6354", font: { family: "Outfit" } } },
                y: { grid: { color: "rgba(0,0,0,0.03)" }, ticks: { color: "#6e6354", font: { family: "Outfit" } } } 
            } 
        }
    });
}

// ============================================================
// OCR (INVOICE ANALYSIS)
// ============================================================
function setupOCR() {
    const dropzone = document.getElementById("ocr-dropzone");
    const fileInput = document.getElementById("ocr-file-input");

    dropzone.addEventListener("dragover", e => { e.preventDefault(); dropzone.classList.add("drag-over"); });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag-over"));
    dropzone.addEventListener("drop", e => { e.preventDefault(); dropzone.classList.remove("drag-over"); handleOCRFile(e.dataTransfer.files[0]); });
    fileInput.addEventListener("change", () => { if (fileInput.files[0]) handleOCRFile(fileInput.files[0]); });
}

async function handleOCRFile(file) {
    if (!file) return;
    const preview = document.getElementById("ocr-preview");
    const status = document.getElementById("ocr-status");
    const saveBtn = document.getElementById("ocr-save-btn");
    const resultsEl = document.getElementById("ocr-result-fields");

    preview.style.display = "block";
    status.textContent = "🔍 AI analyzing document...";
    resultsEl.innerHTML = "";
    saveBtn.style.display = "none";

    // Call backend OCR upload API
    const formData = new FormData();
    formData.append("file", file);

    try {
        const res = await fetch(`/api/ai/ocr?business_id=${ACTIVE_BUSINESS_ID}`, {
            method: "POST",
            headers: { "Authorization": `Bearer ${TOKEN}` },
            body: formData
        });
        const extracted = await res.json();
        if (res.ok) {
            const cur = ACTIVE_BUSINESS?.currency || "OMR";
            status.textContent = `✅ AI OCR Complete: ${file.name}`;
            
            resultsEl.innerHTML = `
                <p style="font-size:0.8rem; color:var(--text-secondary); margin-bottom:0.75rem">AI has extracted the following details. Please review before saving:</p>
                <div class="form-row">
                    <div class="form-group"><label>Title</label><input type="text" id="ocr-title" value="${extracted.title}"></div>
                    <div class="form-group"><label>Partner / Vendor</label><input type="text" id="ocr-partner" value="${extracted.partner_name}"></div>
                </div>
                <div class="form-row">
                    <div class="form-group"><label>Amount (${cur})</label><input type="number" id="ocr-amount" step="0.001" value="${extracted.amount}"></div>
                    <div class="form-group"><label>Reference #</label><input type="text" id="ocr-ref" value="${extracted.reference_number}"></div>
                </div>`;
            saveBtn.style.display = "block";

            saveBtn.onclick = async () => {
                const payload = {
                    title: document.getElementById("ocr-title").value,
                    amount: parseFloat(document.getElementById("ocr-amount").value),
                    transaction_type: "expense",
                    category: extracted.category,
                    partner_name: document.getElementById("ocr-partner").value,
                    reference_number: document.getElementById("ocr-ref").value,
                    payment_method: extracted.payment_method,
                    status: "Paid",
                    vat_applicable: extracted.vat_applicable,
                    invoice_attached: true
                }
                
                const saveRes = await apiAuth("POST", `/api/transactions?business_id=${ACTIVE_BUSINESS_ID}`, payload);
                if (saveRes && saveRes.id) {
                    showToast("OCR transaction saved successfully!");
                    preview.style.display = "none";
                    await loadTransactions();
                    await refreshDashboard();
                }
            }
        } 
        else {
            status.textContent = "❌ OCR extraction failed.";
            showToast("Failed to process receipt.", true);
        }
    }
            
            catch (err) {
        status.textContent = "❌ Network error.";
        showToast("Error uploading file.", true);}
    

// ============================================================
// TEAM ACCESS PERMISSIONS
// ============================================================
function setupTeammates() {
    const form = document.getElementById("teammate-form");
    form.addEventListener("submit", async e => {
        e.preventDefault();
        
        const payload = {
            username_or_email: document.getElementById("invite-username").value,
            role: document.getElementById("invite-role").value
        };

        const res = await apiAuth("POST", `/api/businesses/${ACTIVE_BUSINESS_ID}/teammates`, payload);
        if (res && res.user_id) {
            showToast(`Teammate '${res.username}' invited as ${res.role}!`);
            form.reset();
            await loadTeammates();
        }
    });
}

async function loadTeammates() {
    const listContainer = document.getElementById("teammates-list-container");
    listContainer.innerHTML = `<div class="empty-state">Loading access list...</div>`;
    
    // Check permission - block invite form if current user is not Owner
    const inviteCard = document.getElementById("teammate-invite-card");
    const role = ACTIVE_BUSINESS?.active_role || "Owner";
    if (role !== "Owner") {
        inviteCard.style.opacity = "0.5";
        inviteCard.querySelectorAll("input, select, button").forEach(el => el.disabled = true);
        inviteCard.querySelector("h3").innerHTML = "Invite Teammate <small style='color:var(--color-warning); font-size:0.75rem'>(Owner Only)</small>";
    } else 
        {
        inviteCard.style.opacity = "1";
        inviteCard.querySelectorAll("input, select, button").forEach(el => el.disabled = false);
        inviteCard.querySelector("h3").innerHTML = "Invite Teammate";
    }

    const members = await apiAuth("GET", `/api/businesses/${ACTIVE_BUSINESS_ID}/teammates`);
    if (!members) return;
    
    listContainer.innerHTML = "";
    members.forEach(m => {
        const item = document.createElement("div");
        item.className = "teammate-row";
        
        // Show delete button only if current user is Owner
        const showDelete = role === "Owner" && m.role !== "Owner";
        const deleteBtn = showDelete ? `<button class="delete-btn" onclick="removeTeammate(${m.user_id})">🗑</button>` : "";
        
        const roleColors = { Owner: "var(--color-primary)", Accountant: "var(--color-profit)", Auditor: "var(--color-runway)", Staff: "var(--text-secondary)" };
        const color = roleColors[m.role] || "var(--text-secondary)";

        item.innerHTML = `
            <div class="teammate-info">
                <h5>${esc(m.username)} <span style="color:${color}; font-weight:700; font-size:0.75rem; margin-left:0.5rem">[${m.role}]</span></h5>
                <p>${esc(m.email)}</p>
            </div>
            ${deleteBtn}`;
        listContainer.appendChild(item);
    });
}

async function removeTeammate(userId) {
    if (!confirm("Revoke this user's access permissions to this business?")) return;
    const res = await fetch(`/api/businesses/${ACTIVE_BUSINESS_ID}/teammates/${userId}`, {
        method: "DELETE",
        headers: authHeaders()
    });
    if (res.ok) {
        showToast("Teammate access revoked.");
        await loadTeammates();
    } else {
        const data = await res.json();
        showToast(data.detail || "Error revoking teammate.", true);
    }
}

// ============================================================
// REPORTS GENERATION
// ============================================================
function setupReports() {
    const vatBtn = document.getElementById("vat-form-btn");
    const invBtn = document.getElementById("investor-deck-btn");

    vatBtn.addEventListener("click", async () => {
        const report = await apiAuth("GET", `/api/tax/filing-report?business_id=${ACTIVE_BUSINESS_ID}`);
        if (!report) return;

        const boxEl = document.getElementById("tax-filing-report-box");
        boxEl.style.display = "block";
        document.getElementById("tax-report-header").innerHTML = `${report.company_name} — VAT Return Form <small style='color:var(--text-secondary)'>(${report.country} Tax Authority)</small>`;

        const tbody = document.getElementById("tax-report-body");
        tbody.innerHTML = "";
        
        const cur = report.currency;
        const boxes = report.boxes;

        for (const [key, details] of Object.entries(boxes)) {
            const tr = document.createElement("tr");
            const boxNum = key.split("_")[0];
            const cleanTitle = key.split("_").slice(1).join(" ").toUpperCase();
            
            // Check box contents
            const netAmt = details.net_amount !== undefined ? fmt(details.net_amount, cur) : "—";
            const taxAmt = details.vat_amount !== undefined ? fmt(details.vat_amount, cur) : 
                             (details.vat_payable !== undefined ? fmt(details.vat_payable, cur) : "—");

            tr.innerHTML = `
                <td><strong>Box ${boxNum}</strong></td>
                <td><strong>${cleanTitle}</strong><br><small style="color:var(--text-secondary)">${details.description}</small></td>
                <td style="text-align:right">${netAmt}</td>
                <td style="text-align:right; font-weight:700; color:${key.includes('due')?'var(--color-warning)':''}">${taxAmt}</td>`;
            tbody.appendChild(tr);
        }
    });

    invBtn.addEventListener("click", async () => {
        const [fc, recs] = await Promise.all([
            apiAuth("GET", `/api/ai/forecast?business_id=${ACTIVE_BUSINESS_ID}&months=36`),
            apiAuth("GET", `/api/ai/recommendations?business_id=${ACTIVE_BUSINESS_ID}`)
        ]);
        if (!fc || !recs) return;

        const boxEl = document.getElementById("investor-summary-box");
        boxEl.style.display = "block";

        document.getElementById("inv-health-score").textContent = `${fc.survival_score} / 100`;
        
        // Operational efficiency based on margins
        const opex = fc.projected_burn_rate;
        const rev = fc.projected_revenue;
        const efficiency = rev > 0 ? ((rev - opex) / rev * 100) : 0.0;
        document.getElementById("inv-efficiency-score").textContent = `${efficiency.toFixed(1)}%`;
        
        document.getElementById("inv-solvency-score").textContent = fc.projected_runway >= 999 ? "∞ Runway" : `${fc.projected_runway} Mo`;

        // Compose AI Pitch note
        const noteEl = document.getElementById("investor-note");
        noteEl.innerHTML = `
            <strong>🤖 FinSmart AI investor assessment:</strong><br>
            "This company operates in the <strong>${ACTIVE_BUSINESS.industry}</strong> sector in <strong>${ACTIVE_BUSINESS.country}</strong>. 
            The AI Stability Score is evaluated at <strong>${fc.survival_score}/100</strong>, reflecting a cash runway of <strong>${fc.projected_runway} months</strong>. 
            Gross monthly sales averages <strong>${fmt(rev, fc.currency)}</strong> against operating burn of <strong>${fmt(opex, fc.currency)}</strong>. 
            Recommended strategy: maintain positive margins to bolster investor solvency ratings."`;
    });
}

function loadReportsTab() {
    // Reset view boxes
    document.getElementById("tax-filing-report-box").style.display = "none";
    document.getElementById("investor-summary-box").style.display = "none";
}

function openPrintReport() {
    const year = new Date().getFullYear();
    window.open(`/api/reports/print?year=${year}&business_id=${ACTIVE_BUSINESS_ID}&token=${TOKEN}`, "_blank");
}

function downloadLedgerCSV() {
    const year = new Date().getFullYear();
    window.open(`/api/reports/csv?year=${year}&business_id=${ACTIVE_BUSINESS_ID}&token=${TOKEN}`, "_blank");
}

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
    return { missing_invoice: "Missing Documentation", abnormal_spending: "Abnormal Expenditure", category_validation: "Classification Mismatch", price_variance_anomaly: "ML Price Deviation" }[type] || "Compliance Flag";
}

function authHeaders() {
    return { "Content-Type": "application/json", "Authorization": `Bearer ${TOKEN}` };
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
        if (!res.ok) { showToast(json.detail || "An error occurred.", true); return null; }
        return json;
    } catch (e) { showToast("Network error. Is the server running?", true); return null; }
}

async function api(method, path, body) {
    try {
        const opts = { method, headers: { "Content-Type": "application/json" } };
        if (body) opts.body = JSON.stringify(body);
        const res = await fetch(path, opts);
        const json = await res.json();
        if (!res.ok) { showToast(json.detail || "An error occurred.", true); return null; }
        return json;
    } catch (e) { showToast("Network error.", true); return null; }
}

async function loadUserProfile() {
    USER_PROFILE = await apiAuth("GET", "/api/auth/me");
}

function showToast(msg, isError = false) {
    const t = document.getElementById("toast");
    t.textContent = msg;
    t.className = "toast" + (isError ? " error" : "");
    t.classList.add("show");
    setTimeout(() => t.classList.remove("show"), 3500);
}

function updateVatCalculation() {
    const amountEl = document.getElementById("amount");
    if (!amountEl) return 0;
    const amountVal = parseFloat(amountEl.value);
    const vatApplicable = document.getElementById("vat_applicable").checked;
    const vatMode = document.getElementById("vat_mode").value;
    const country = (ACTIVE_BUSINESS && ACTIVE_BUSINESS.country) || "Oman";
    const cur = (ACTIVE_BUSINESS && ACTIVE_BUSINESS.currency) || "OMR";
    
    const localVatRates = { Oman: 5, UAE: 5, KSA: 15, Bahrain: 10, Qatar: 5, Kuwait: 5 };
    const ratePct = localVatRates[country] || 5;
    const rate = ratePct / 100.0;
    
    // Update labels
    document.querySelectorAll(".vat-pct-label-sub").forEach(el => el.textContent = ratePct);
    
    let net = 0.0;
    let vat = 0.0;
    let total = 0.0;
    
    if (!isNaN(amountVal) && amountVal > 0) {
        if (!vatApplicable) {
            net = amountVal;
            vat = 0.0;
            total = amountVal;
        } else {
            if (vatMode === "inclusive") {
                total = amountVal;
                vat = total * (rate / (1.0 + rate));
                net = total - vat;
            } else {
                net = amountVal;
                vat = net * rate;
                total = net + vat;
            }
        }
    }
    
    document.getElementById("vat-calc-net").textContent = fmt(net, cur);
    document.getElementById("vat-calc-tax").textContent = fmt(vat, cur);
    document.getElementById("vat-calc-total").textContent = fmt(total, cur);
    
    return total;
}

function setupAIChat() {
    const toggleBtn = document.getElementById("ai-chat-toggle");
    const container = document.getElementById("ai-chat-container");
    const closeBtn = document.getElementById("ai-chat-close");
    const form = document.getElementById("ai-chat-form");
    const input = document.getElementById("ai-chat-input");
    const messagesEl = document.getElementById("ai-chat-messages");}
    
    if (!toggleBtn) return;
    
    toggleBtn.addEventListener("click", () => {
        const isHidden = container.style.display === "none";
        container.style.display = isHidden ? "flex" : "none";
        if (isHidden) {
            messagesEl.scrollTop = messagesEl.scrollHeight;
            input.focus();
            const pulse = toggleBtn.querySelector(".chat-badge-pulse");
            if (pulse) pulse.style.display = "none";
        }
    });
    
    closeBtn.addEventListener("click", () => {
        container.style.display = "none";
    });
    
    document.querySelectorAll(".suggest-chip").forEach(chip => {
        chip.addEventListener("click", async () => {
            const query = chip.getAttribute("data-query");
            let text = "";
            if (query === "runway") text = "Check my runway status";
            else if (query === "tax") text = "What is my VAT status?";
            else if (query === "audit") text = "Do I have any audit alerts?";
            
            if (text) {
                await sendChatMessage(text);
            }
        });
    });
    
    form.addEventListener("submit", async e => {
        e.preventDefault();
        const text = input.value.trim();
        if (!text) return;
        input.value = "";
        await sendChatMessage(text);
    });
    
    async function sendChatMessage(text) {
        appendMessage("user", text);
        
        const typingId = "bot-typing-" + Date.now();
        appendMessage("bot", "...", typingId);
        
        try {
            const res = await apiAuth("POST", `/api/ai/chat?business_id=${ACTIVE_BUSINESS_ID}`, { message: text });
            const typingEl = document.getElementById(typingId);
            if (typingEl) {
                typingEl.remove();
            }
            if (res && res.reply) {
                appendMessage("bot", res.reply);
            } else {
                appendMessage("bot", "Sorry, I encountered an issue analyzing your request.");
            }
        } 
        catch (err) {
            const typingEl = document.getElementById(typingId);
            if (typingEl) typingEl.remove();
            appendMessage("bot", "Network error. Please try again.");
        }
    }
    
    function appendMessage(sender, text, id = null) {
        const wrapper = document.createElement("div");
        wrapper.className = `chat-msg ${sender}`;
        if (id) wrapper.id = id;
        
        let htmlText = esc(text);
        htmlText = htmlText.replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>");
        htmlText = htmlText.replace(/\*(.*?)\*/g, "<em>$1</em>");
        
        wrapper.innerHTML = `<div class="msg-bubble">${htmlText}</div>`;
        messagesEl.appendChild(wrapper);
        messagesEl.scrollTop = messagesEl.scrollHeight;
    }
