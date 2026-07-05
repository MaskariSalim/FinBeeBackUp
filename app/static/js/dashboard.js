// ============================================================
// FinBee — Dashboard Analytics, Forecasting, Teammates & AI Chat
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
    setupCorporateTax();
    setupMultiBusiness();
    setupAIChat();
    setupPublicChat();

    document.getElementById("logout-btn").addEventListener("click", logout);

    if (TOKEN) {
        verifyAndEnterApp();
    }
});

// ============================================================
// NAVIGATION TABS
// ============================================================
function setupTabs() {
    document.querySelectorAll(".nav-item").forEach(item => {
        item.addEventListener("click", () => {
            document.querySelectorAll(".nav-item").forEach(n => n.classList.remove("active"));
            document.querySelectorAll(".tab-panel").forEach(p => p.classList.remove("active"));
           
            item.classList.add("active");
            const tabId = item.getAttribute("data-tab");
            document.getElementById(tabId).classList.add("active");
           
            if (tabId === "dashboard-tab") refreshDashboard();
            else if (tabId === "transactions-tab") loadTransactions();
            else if (tabId === "vat-tab") refreshVatTab();
            else if (tabId === "audit-tab") loadAuditLogs();
            else if (tabId === "forecast-tab") runForecast();
            else if (tabId === "team-tab") loadTeammates();
            else if (tabId === "reports-tab") loadReportsTab();
        });
    });
}

// ============================================================
// INITIALIZATION & DASHBOARD KPI RENDER
// ============================================================
async function initApp() {
    populateBusinessSwitcher();
    await refreshDashboard();
    await loadTransactions();
}

async function refreshDashboard() {
    const data = await apiAuth("GET", `/api/dashboard?business_id=${ACTIVE_BUSINESS_ID}`);
    if (!data) return;
   
    // Sync profile
    USER_PROFILE = data.user_profile;
   
    const cur = data.summary.currency;
    document.getElementById("stat-revenue").textContent = fmt(data.summary.gross_revenue, cur);
    document.getElementById("stat-profit").textContent = fmt(data.summary.net_profit, cur);
    document.getElementById("stat-profit").style.color = data.summary.net_profit >= 0 ? "var(--color-profit)" : "var(--color-warning)";
    document.getElementById("stat-margin").textContent = data.summary.profit_margin.toFixed(1) + "%";
   
    const rwy = data.summary.cash_flow.runway;
    document.getElementById("stat-runway").textContent = rwy >= 999 ? "∞ Months" : rwy.toFixed(1) + " Months";

    const badge = document.getElementById("audit-badge-count");
    badge.textContent = data.audit_flags.length > 0 ? data.audit_flags.length : "";
   
    loadInsightsFeed();
    renderCharts(data.summary);
}

async function loadInsightsFeed() {
    const list = document.getElementById("dashboard-insights-list");
    list.innerHTML = `<div class="empty-state">Loading intelligence advice...</div>`;
   
    const insights = await apiAuth("GET", `/api/ai/recommendations?business_id=${ACTIVE_BUSINESS_ID}`);
    if (!insights || insights.length === 0) {
        list.innerHTML = `<div class="empty-state">No active recommendations. Your finances are stable.</div>`;
        return;
    }

    list.innerHTML = "";
    insights.forEach(f => {
        const item = document.createElement("div");
        const typeBorderColor = f.type === "danger" ? "var(--color-warning)" :
                                f.type === "success" ? "var(--color-profit)" : "var(--color-margin)";
        const typeBgColor = f.type === "danger" ? "var(--color-warning-bg)" :
                             f.type === "success" ? "var(--color-profit-bg)" : "#fef3c7";
       
        item.className = "audit-alert-item";
        item.style.borderColor = typeBorderColor;
        item.style.backgroundColor = typeBgColor;
       
        const icon = f.type === "danger" ? "🚨" : f.type === "success" ? "💡" : "⚠️";
       
        item.innerHTML = `<div style="font-size:1.2rem">${icon}</div>
            <div class="audit-alert-details">
                <h5 style="color:${typeBorderColor}">${f.title}</h5>
                <p style="color:var(--text-primary)">${esc(f.message)}</p>
            </div>`;
        list.appendChild(item);
    });
}

function renderCharts(summary) {
    const cogs = summary.expense_breakdown.cogs;
    const opex = summary.expense_breakdown.operating_expenses;
    const cur = summary.currency;

    const textCol = document.documentElement.classList.contains("dark-theme") ? "#c2b7a9" : "#6e6354";
    const gridCol = document.documentElement.classList.contains("dark-theme") ? "rgba(255, 255, 255, 0.05)" : "rgba(0,0,0,0.03)";

    const expCtx = document.getElementById("expenseChart").getContext("2d");
    if (expenseChartInstance) expenseChartInstance.destroy();
    expenseChartInstance = new Chart(expCtx, {
        type: "doughnut",
        data: {
            labels: cogs === 0 && opex === 0 ? ["No Expenses Yet"] : ["COGS (Direct)", "Operating Expenses"],
            datasets: [{
                data: cogs === 0 && opex === 0 ? [1] : [cogs, opex],
                backgroundColor: cogs === 0 && opex === 0 ? ["#eae6df"] : ["#10b981", "#d97706"],
                borderWidth: 0
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    position: "bottom",
                    labels: { color: textCol, font: { family: "Plus Jakarta Sans", size: 12 } }
                }
            }
        }
    });

    const cfCtx = document.getElementById("cashFlowChart").getContext("2d");
    if (cashFlowChartInstance) cashFlowChartInstance.destroy();
    cashFlowChartInstance = new Chart(cfCtx, {
        type: "bar",
        data: {
            labels: [`Revenue (${cur})`, `Expenses (${cur})`, `Net Profit (${cur})`],
            datasets: [{
                data: [summary.gross_revenue, cogs + opex, summary.net_profit],
                backgroundColor: ["rgba(16, 185, 129, 0.7)", "rgba(71, 85, 105, 0.7)", summary.net_profit >= 0 ? "rgba(217, 119, 6, 0.7)" : "rgba(239, 68, 68, 0.7)"],
                borderColor: ["#10b981", "#475569", summary.net_profit >= 0 ? "#d97706" : "#ef4444"],
                borderWidth: 1.5,
                borderRadius: 6
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: {
                x: { grid: { color: gridCol }, ticks: { color: textCol, font: { family: "Plus Jakarta Sans" } } },
                y: { grid: { color: gridCol }, ticks: { color: textCol, font: { family: "Plus Jakarta Sans" } } }
            }
        }
    });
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

    const res = await apiAuth("GET", `/api/ai/forecast?business_id=${ACTIVE_BUSINESS_ID}&months=${activeForecastMonths}&staff=${staff}&rent=${rent}&revenue=${revenue}&marketing=${marketing}`);
    if (!res) return;

    const cur = res.currency;
    document.getElementById("fc-burn").textContent = fmt(res.projected_burn_rate, cur) + "/mo";
    document.getElementById("fc-revenue").textContent = fmt(res.projected_revenue, cur) + "/mo";
    document.getElementById("fc-runway").textContent = res.projected_runway >= 999 ? "∞ Months" : res.projected_runway.toFixed(1) + " Months";

    const monthsLabels = res.monthly_projections.map(p => p.month);
    const cashPoints = res.monthly_projections.map(p => p.cash);

    document.getElementById("forecast-warning").style.display = res.shortfall_projected ? "block" : "none";

    const textCol = document.documentElement.classList.contains("dark-theme") ? "#c2b7a9" : "#6e6354";
    const gridCol = document.documentElement.classList.contains("dark-theme") ? "rgba(255, 255, 255, 0.05)" : "rgba(0,0,0,0.03)";

    const fcCtx = document.getElementById("forecastChart").getContext("2d");
    if (forecastChartInstance) forecastChartInstance.destroy();
    forecastChartInstance = new Chart(fcCtx, {
        type: "line",
        data: {
            labels: monthsLabels,
            datasets: [{
                label: `Projected Cash (${cur})`,
                data: cashPoints,
                borderColor: "#d97706",
                backgroundColor: "rgba(217, 119, 6, 0.08)",
                fill: true,
                tension: 0.35,
                pointBackgroundColor: "#d97706",
                pointRadius: monthsLabels.length > 20 ? 1 : 4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: {
                x: { grid: { color: gridCol }, ticks: { color: textCol, font: { family: "Plus Jakarta Sans" } } },
                y: { grid: { color: gridCol }, ticks: { color: textCol, font: { family: "Plus Jakarta Sans" } } }
            }
        }
    });
}

// ============================================================
// VOICE & FREEFORM TEXT PARSING (NLP CONSOLE)
// ============================================================
function setupVoiceNLP() {
    const input = document.getElementById("nlp-command-input");
    const micBtn = document.getElementById("nlp-mic-btn");

    if (input) {
        input.addEventListener("keydown", async e => {
            if (e.key === "Enter") {
                const text = input.value.trim();
                if (!text) return;
                input.value = "";
                showToast("AI analyzing prompt...");
                await parseNLPText(text);
            }
        });
    }

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SpeechRecognition && micBtn) {
        const recognition = new SpeechRecognition();
        recognition.continuous = false;
        recognition.lang = ACTIVE_BUSINESS?.country === "Oman" ? "ar-OM" : "en-US";

        micBtn.addEventListener("click", () => {
            if (micBtn.classList.contains("listening")) {
                recognition.stop();
            } else {
                const isOman = ACTIVE_BUSINESS?.country === "Oman";
                recognition.lang = isOman ? "ar-OM" : "en-US";
                recognition.start();
                micBtn.classList.add("listening");
                showToast("AI listening... Speak now.");
            }
        });

        recognition.onresult = async event => {
            const transcript = event.results[0][0].transcript;
            input.value = transcript;
            showToast(`Voice transcribed: "${transcript}"`);
            await parseNLPText(transcript);
        };

        recognition.onerror = () => {
            micBtn.classList.remove("listening");
            showToast("Voice transcription error.", true);
        };

        recognition.onend = () => {
            micBtn.classList.remove("listening");
        };
    } else if (micBtn) {
        micBtn.title = "Voice recognition not supported in this browser";
        micBtn.style.opacity = "0.5";
    }
}

async function parseNLPText(text) {
    const draft = await apiAuth("POST", `/api/ai/voice-nlp?business_id=${ACTIVE_BUSINESS_ID}`, { text });
    if (!draft) return;

    const card = document.getElementById("draft-confirmation-card");
    card.style.display = "block";

    document.getElementById("draft-title").value = draft.title;
    document.getElementById("draft-partner").value = draft.partner_name;
    document.getElementById("draft-amount").value = draft.amount;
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
}

// ============================================================
// TEAM ACCESS PERMISSIONS
// ============================================================
function setupTeammates() {
    const form = document.getElementById("teammate-form");
    if (form) {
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
}

async function loadTeammates() {
    const listContainer = document.getElementById("teammates-list-container");
    if (!listContainer) return;
    listContainer.innerHTML = `<div class="empty-state">Loading access list...</div>`;
   
    const inviteCard = document.getElementById("teammate-invite-card");
    const role = ACTIVE_BUSINESS?.active_role || "Owner";
    if (role !== "Owner") {
        inviteCard.style.opacity = "0.5";
        inviteCard.querySelectorAll("input, select, button").forEach(el => el.disabled = true);
        inviteCard.querySelector("h3").innerHTML = "Invite Teammate <small style='color:var(--color-warning); font-size:0.75rem'>(Owner Only)</small>";
    } else {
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
    const invBtn = document.getElementById("investor-summary-btn");

    if (vatBtn) {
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
    }

    if (invBtn) {
        invBtn.addEventListener("click", async () => {
            const [fc, recs] = await Promise.all([
                apiAuth("GET", `/api/ai/forecast?business_id=${ACTIVE_BUSINESS_ID}&months=36`),
                apiAuth("GET", `/api/ai/recommendations?business_id=${ACTIVE_BUSINESS_ID}`)
            ]);
            if (!fc || !recs) return;

            const boxEl = document.getElementById("investor-summary-box");
            boxEl.style.display = "block";

            document.getElementById("inv-health-score").textContent = `${fc.survival_score} / 100`;
           
            const opex = fc.projected_burn_rate;
            const rev = fc.projected_revenue;
            const efficiency = rev > 0 ? ((rev - opex) / rev * 100) : 0.0;
            document.getElementById("inv-efficiency-score").textContent = `${efficiency.toFixed(1)}%`;
            document.getElementById("inv-solvency-score").textContent = fc.projected_runway >= 999 ? "∞ Runway" : `${fc.projected_runway} Mo`;

            const noteEl = document.getElementById("investor-note");
            noteEl.innerHTML = `
                <strong>🤖 FinBee AI investor assessment:</strong><br>
                "This company operates in the <strong>${ACTIVE_BUSINESS.industry}</strong> sector in <strong>${ACTIVE_BUSINESS.country}</strong>.
                The AI Stability Score is evaluated at <strong>${fc.survival_score}/100</strong>, reflecting a cash runway of <strong>${fc.projected_runway} months</strong>.
                Gross monthly sales averages <strong>${fmt(rev, fc.currency)}</strong> against operating burn of <strong>${fmt(opex, fc.currency)}</strong>.
                Recommended strategy: maintain positive margins to bolster investor solvency ratings."`;
        });
    }

    // Interactive Report Builder Event Listeners
    const frameworkSelect = document.getElementById("report-framework");
    const yearSelect = document.getElementById("report-year");
    if (frameworkSelect && yearSelect) {
        frameworkSelect.addEventListener("change", updateReportPreview);
        yearSelect.addEventListener("change", updateReportPreview);
        document.querySelectorAll(".report-statement-chk").forEach(chk => {
            chk.addEventListener("change", updateReportPreview);
        });

        // Event listeners for statement selection buttons
        document.querySelectorAll(".report-statement-tabs .btn-tab").forEach(btn => {
            btn.addEventListener("click", () => {
                document.querySelectorAll(".report-statement-tabs .btn-tab").forEach(b => b.classList.remove("active"));
                btn.classList.add("active");
                updateReportPreview();
            });
        });

        // Auto-resize iframe height to match content height (removing internal scrollbars)
        const iframe = document.getElementById("report-preview-iframe");
        if (iframe) {
            iframe.addEventListener("load", () => {
                try {
                    iframe.style.height = "auto";
                    const doc = iframe.contentDocument || iframe.contentWindow.document;
                    iframe.style.height = (doc.documentElement.scrollHeight + 15) + "px";
                } catch (e) {
                    console.error("Iframe resize error:", e);
                }
            });
        }

        window.addEventListener("resize", () => {
            try {
                const iframe = document.getElementById("report-preview-iframe");
                if (iframe && iframe.contentWindow) {
                    iframe.style.height = "auto";
                    const doc = iframe.contentDocument || iframe.contentWindow.document;
                    iframe.style.height = (doc.documentElement.scrollHeight + 15) + "px";
                }
            } catch (e) {}
        });
    }
}

function updateReportPreview() {
    const frameworkSelect = document.getElementById("report-framework");
    const yearSelect = document.getElementById("report-year");
    const iframe = document.getElementById("report-preview-iframe");
    if (!frameworkSelect || !yearSelect || !iframe) return;

    const framework = frameworkSelect.value;
    const year = yearSelect.value;

    // Get selected statement from active tab button
    const activeBtn = document.querySelector(".report-statement-tabs .btn-tab.active");
    const selectedStatement = activeBtn ? activeBtn.getAttribute("data-statement") : "all";

    let statements = "";
    if (selectedStatement === "all") {
        const checkedVals = Array.from(document.querySelectorAll(".report-statement-chk:checked")).map(chk => chk.value);
        statements = checkedVals.length > 0 ? checkedVals.join(",") : "none";
    } else {
        statements = selectedStatement;
    }

    iframe.src = `/api/reports/print?year=${year}&framework=${framework}&statements=${statements}&business_id=${ACTIVE_BUSINESS_ID}&token=${TOKEN}`;
}

function loadReportsTab() {
    document.getElementById("tax-filing-report-box").style.display = "none";
    document.getElementById("investor-summary-box").style.display = "none";

    // Populate Year Dropdown
    const yearSelect = document.getElementById("report-year");
    if (yearSelect) {
        yearSelect.innerHTML = "";
        const currentYear = new Date().getFullYear();
        // Go back 3 years
        for (let y = currentYear; y >= currentYear - 3; y--) {
            const opt = document.createElement("option");
            opt.value = y;
            opt.textContent = `FY ${y}`;
            yearSelect.appendChild(opt);
        }
    }

    // Reset active button to "all" when tab loads
    document.querySelectorAll(".report-statement-tabs .btn-tab").forEach(b => b.classList.remove("active"));
    const allBtn = document.querySelector(".report-statement-tabs .btn-tab[data-statement='all']");
    if (allBtn) allBtn.classList.add("active");

    updateReportPreview();
}

function openPrintReport() {
    const frameworkSelect = document.getElementById("report-framework");
    const yearSelect = document.getElementById("report-year");
    if (!frameworkSelect || !yearSelect) return;

    const framework = frameworkSelect.value;
    const year = yearSelect.value;

    const activeBtn = document.querySelector(".report-statement-tabs .btn-tab.active");
    const selectedStatement = activeBtn ? activeBtn.getAttribute("data-statement") : "all";

    let statements = "";
    if (selectedStatement === "all") {
        const checkedVals = Array.from(document.querySelectorAll(".report-statement-chk:checked")).map(chk => chk.value);
        statements = checkedVals.length > 0 ? checkedVals.join(",") : "none";
    } else {
        statements = selectedStatement;
    }

    window.open(`/api/reports/print?year=${year}&framework=${framework}&statements=${statements}&business_id=${ACTIVE_BUSINESS_ID}&token=${TOKEN}`, "_blank");
}

function downloadLedgerCSV() {
    const yearSelect = document.getElementById("report-year");
    if (!yearSelect) return;
    const year = yearSelect.value;
    window.open(`/api/reports/csv?year=${year}&business_id=${ACTIVE_BUSINESS_ID}&token=${TOKEN}`, "_blank");
}

// ============================================================
// CORPORATE TAX COMPLIANCE
// ============================================================
function setupCorporateTax() {
    const calcBtn = document.getElementById("corporate-tax-btn");
    const closeBtn = document.getElementById("ct-close-btn");
    const overlay = document.getElementById("corporate-tax-overlay");
    const form = document.getElementById("corporate-tax-form");

    if (!calcBtn || !closeBtn || !overlay) return;

    calcBtn.addEventListener("click", async () => {
        overlay.style.display = "flex";
        await loadCorporateTaxProfile();
    });

    closeBtn.addEventListener("click", () => {
        overlay.style.display = "none";
    });

    // Handle UAE Free Zone QFZP toggling visibility
    const fzCheck = document.getElementById("ct-uae-freezone");
    if (fzCheck) {
        fzCheck.addEventListener("change", () => {
            const qfzpWrap = document.querySelector(".ct-uae-qfzp-wrap");
            if (qfzpWrap) qfzpWrap.style.display = fzCheck.checked ? "block" : "none";
        });
    }

    if (form) {
        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            await saveCorporateTaxProfile();
        });
    }
}

async function loadCorporateTaxProfile() {
    const profile = await apiAuth("GET", `/api/tax/profile?business_id=${ACTIVE_BUSINESS_ID}`);
    if (!profile) return;

    document.querySelectorAll(".ct-country-fields").forEach(el => el.style.display = "none");
   
    const country = ACTIVE_BUSINESS.country;
   
    if (country === "Oman") {
        document.querySelector(".ct-oman-fields").style.display = "block";
        document.getElementById("ct-oman-capital").value = profile.share_capital;
        document.getElementById("ct-oman-employees").value = profile.employee_headcount;
        document.getElementById("ct-oman-restricted").checked = profile.is_restricted_category;
    } else if (country === "UAE") {
        document.querySelector(".ct-uae-fields").style.display = "block";
        document.getElementById("ct-uae-freezone").checked = profile.is_free_zone;
        document.querySelector(".ct-uae-qfzp-wrap").style.display = profile.is_free_zone ? "block" : "none";
        document.getElementById("ct-uae-substance").checked = profile.has_economic_substance;
        document.getElementById("ct-uae-activities").checked = profile.only_qualifying_activities;
        document.getElementById("ct-uae-deminimis").checked = profile.passes_de_minimis;
        document.getElementById("ct-uae-sbr").checked = profile.elects_sbr;
    } else if (country === "Saudi Arabia") {
        document.querySelector(".ct-ksa-fields").style.display = "block";
        document.getElementById("ct-ksa-ownership").value = profile.saudi_gcc_ownership_pct;
        document.getElementById("ct-ksa-capital").value = profile.share_capital;
        document.getElementById("ct-ksa-provisions").value = profile.provisions;
        document.getElementById("ct-ksa-rhq").checked = profile.is_rhq;
    } else if (country === "Bahrain") {
        document.querySelector(".ct-bahrain-fields").style.display = "block";
        document.getElementById("ct-bahrain-pillar2").checked = profile.is_multinational_pillar2;
    } else if (country === "Qatar") {
        document.querySelector(".ct-qatar-fields").style.display = "block";
        document.getElementById("ct-qatar-ownership").value = profile.foreign_ownership_pct;
    } else if (country === "Kuwait") {
        document.querySelector(".ct-kuwait-fields").style.display = "block";
        document.getElementById("ct-kuwait-ownership").value = profile.foreign_ownership_pct;
    }

    await runCorporateTaxCalculation();
}

async function saveCorporateTaxProfile() {
    const country = ACTIVE_BUSINESS.country;
    let payload = {};

    if (country === "Oman") {
        payload = {
            share_capital: parseFloat(document.getElementById("ct-oman-capital").value) || 0.0,
            employee_headcount: parseInt(document.getElementById("ct-oman-employees").value) || 0,
            is_restricted_category: document.getElementById("ct-oman-restricted").checked
        };
    } else if (country === "UAE") {
        payload = {
            is_free_zone: document.getElementById("ct-uae-freezone").checked,
            has_economic_substance: document.getElementById("ct-uae-substance").checked,
            only_qualifying_activities: document.getElementById("ct-uae-activities").checked,
            passes_de_minimis: document.getElementById("ct-uae-deminimis").checked,
            elects_sbr: document.getElementById("ct-uae-sbr").checked
        };
    } else if (country === "Saudi Arabia") {
        payload = {
            saudi_gcc_ownership_pct: parseFloat(document.getElementById("ct-ksa-ownership").value) || 0.0,
            share_capital: parseFloat(document.getElementById("ct-ksa-capital").value) || 0.0,
            provisions: parseFloat(document.getElementById("ct-ksa-provisions").value) || 0.0,
            is_rhq: document.getElementById("ct-ksa-rhq").checked
        };
    } else if (country === "Bahrain") {
        payload = {
            is_multinational_pillar2: document.getElementById("ct-bahrain-pillar2").checked
        };
    } else if (country === "Qatar") {
        payload = {
            foreign_ownership_pct: parseFloat(document.getElementById("ct-qatar-ownership").value) || 0.0
        };
    } else if (country === "Kuwait") {
        payload = {
            foreign_ownership_pct: parseFloat(document.getElementById("ct-kuwait-ownership").value) || 0.0
        };
    }

    const res = await apiAuth("POST", `/api/tax/profile?business_id=${ACTIVE_BUSINESS_ID}`, payload);
    if (res) {
        showToast("Tax profile settings saved successfully.");
        await runCorporateTaxCalculation();
    }
}

async function runCorporateTaxCalculation() {
    const yearSelect = document.getElementById("report-year");
    const year = yearSelect ? yearSelect.value : new Date().getFullYear();

    const summary = await apiAuth("GET", `/api/tax/corporate-summary?business_id=${ACTIVE_BUSINESS_ID}&year=${year}`);
    if (!summary) return;

    const cur = summary.currency;
    document.getElementById("ct-res-revenue").textContent = fmt(summary.gross_revenue, cur);
    document.getElementById("ct-res-profit").textContent = fmt(summary.net_profit, cur);
    document.getElementById("ct-res-base").textContent = fmt(summary.taxable_profit, cur);
   
    const zakatRow = document.getElementById("ct-res-zakat-row");
    if (summary.zakat_liability > 0 || summary.country === "Saudi Arabia" || (summary.country === "Kuwait" && summary.zakat_liability > 0)) {
        zakatRow.style.display = "flex";
        document.getElementById("ct-res-zakat").textContent = fmt(summary.zakat_liability, cur);
    } else {
        zakatRow.style.display = "none";
    }

    document.getElementById("ct-res-cit").textContent = fmt(summary.corporate_tax_liability, cur);
    document.getElementById("ct-res-total").textContent = fmt(summary.total_liability, cur);

    document.getElementById("ct-deadline-text").innerHTML = `Filing Deadline: <strong>${summary.filing_deadline}</strong>`;
   
    const countText = document.getElementById("ct-countdown-text");
    if (summary.days_remaining > 0) {
        countText.textContent = `⏰ ${summary.days_remaining} days remaining until filing due date`;
        countText.style.color = "var(--color-profit)";
    } else {
        countText.textContent = `⚠️ Filing deadline has passed! File immediately.`;
        countText.style.color = "var(--color-warning)";
    }

    const warnList = document.getElementById("ct-warnings-list");
    warnList.innerHTML = "";
    if (summary.compliance_warnings && summary.compliance_warnings.length > 0) {
        summary.compliance_warnings.forEach(w => {
            const badge = document.createElement("div");
            badge.className = "teammate-row";
            badge.style.padding = "0.6rem 0.8rem";
            badge.style.background = w.includes("OVERDUE") || w.includes("Failed") ? "var(--color-warning-bg)" : "var(--color-primary-light)";
            badge.style.color = w.includes("OVERDUE") || w.includes("Failed") ? "var(--color-warning)" : "var(--color-primary)";
            badge.style.border = "none";
            badge.style.fontSize = "0.8rem";
            badge.style.fontWeight = "600";
            badge.style.borderRadius = "8px";
            badge.textContent = w;
            warnList.appendChild(badge);
        });
    } else {
        warnList.innerHTML = `<div style="color:var(--text-muted); font-size:0.85rem; font-style:italic">No issues detected. Fully compliant.</div>`;
    }
}

// ============================================================
// GLOBAL COMPACT & MULTI-BUSINESS CONFIG
// ============================================================
async function loadBusinesses() {
    const list = await apiAuth("GET", "/api/businesses");
    if (list && list.length > 0) {
        BUSINESSES_LIST = list;
        const ids = list.map(b => b.id.toString());
        if (!ACTIVE_BUSINESS_ID || !ids.includes(ACTIVE_BUSINESS_ID)) {
            ACTIVE_BUSINESS_ID = list[0].id.toString();
            localStorage.setItem("finbee_active_business_id", ACTIVE_BUSINESS_ID);
        }
        ACTIVE_BUSINESS = list.find(b => b.id.toString() === ACTIVE_BUSINESS_ID);
    }
}

function setupMultiBusiness() {
    const select = document.getElementById("business-switcher");
    if (!select) return;
    select.addEventListener("change", async () => {
        ACTIVE_BUSINESS_ID = select.value;
        localStorage.setItem("finbee_active_business_id", ACTIVE_BUSINESS_ID);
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

    if (createBtn && overlay && cancelBtn && form) {
        createBtn.addEventListener("click", () => overlay.style.display = "flex");
        cancelBtn.addEventListener("click", () => overlay.style.display = "none");
        document.getElementById("cb-vat").addEventListener("change", e => {
            document.getElementById("cb-vat-number-wrap").style.display = e.target.checked ? "block" : "none";
        });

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
                localStorage.setItem("finbee_active_business_id", ACTIVE_BUSINESS_ID);
               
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

// ============================================================
// CONVERSATIONAL AI CHATS (WIDGET, PUBLIC & FULLPAGE TAB)
// ============================================================
function setupPublicChat() {
    const form = document.getElementById("public-chat-form");
    const input = document.getElementById("public-chat-input");
    const messagesEl = document.getElementById("public-chat-messages");

    if (!form) return;

    form.addEventListener("submit", async e => {
        e.preventDefault();
        const text = input.value.trim();
        if (!text) return;
        input.value = "";

        appendPublicMessage("user", text);

        const typingId = "public-typing-" + Date.now();
        appendPublicMessage("bot", "...", typingId);

        try {
            const res = await api("POST", "/api/ai/public-chat", { message: text });
            const typingEl = document.getElementById(typingId);
            if (typingEl) typingEl.remove();

            if (res && res.reply) {
                appendPublicMessage("bot", res.reply);
            } else {
                appendPublicMessage("bot", "Sorry, I encountered an issue analyzing your request.");
            }
        } catch (err) {
            const typingEl = document.getElementById(typingId);
            if (typingEl) typingEl.remove();
            appendPublicMessage("bot", "Network error. Please try again.");
        }
    });

    function appendPublicMessage(sender, text, id = null) {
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
}

function setupAIChat() {
    // 1. Floating Widget Chat
    const toggleBtn = document.getElementById("ai-chat-toggle");
    const container = document.getElementById("ai-chat-container");
    const closeBtn = document.getElementById("ai-chat-close");
    const widgetForm = document.getElementById("ai-chat-form");
    const widgetInput = document.getElementById("ai-chat-input");
    const widgetMessages = document.getElementById("ai-chat-messages");
   
    if (toggleBtn) {
        toggleBtn.addEventListener("click", () => {
            const isHidden = container.style.display === "none";
            container.style.display = isHidden ? "flex" : "none";
            if (isHidden) {
                widgetMessages.scrollTop = widgetMessages.scrollHeight;
                widgetInput.focus();
                const pulse = toggleBtn.querySelector(".chat-badge-pulse");
                if (pulse) pulse.style.display = "none";
            }
        });
       
        closeBtn.addEventListener("click", () => {
            container.style.display = "none";
        });
       
        widgetForm.addEventListener("submit", async e => {
            e.preventDefault();
            const text = widgetInput.value.trim();
            if (!text) return;
            widgetInput.value = "";
            await sendChat(text, "widget");
        });
       
        document.querySelectorAll(".ai-chat-suggest .suggest-chip").forEach(chip => {
            chip.addEventListener("click", async () => {
                const query = chip.getAttribute("data-query");
                let text = "";
                if (query === "runway") text = "Check my runway status";
                else if (query === "tax") text = "What is my VAT status?";
                else if (query === "audit") text = "Do I have any audit alerts?";
                if (text) await sendChat(text, "widget");
            });
        });
    }

    // 2. Full Page Advisor Tab Chat
    const pageForm = document.getElementById("ai-page-chat-form");
    const pageInput = document.getElementById("ai-page-chat-input");
    const pageMessages = document.getElementById("ai-page-chat-messages");

    if (pageForm) {
        pageForm.addEventListener("submit", async e => {
            e.preventDefault();
            const text = pageInput.value.trim();
            if (!text) return;
            pageInput.value = "";
            await sendChat(text, "page");
        });

        document.querySelectorAll(".ai-page-suggest-chips .suggest-chip").forEach(chip => {
            chip.addEventListener("click", async () => {
                const query = chip.getAttribute("data-query");
                let text = "";
                if (query === "runway") text = "Check my runway status";
                else if (query === "tax") text = "What is my VAT status?";
                else if (query === "audit") text = "Do I have any audit alerts?";
                if (text) await sendChat(text, "page");
            });
        });
    }

    async function sendChat(text, target) {
        const messagesEl = target === "widget" ? widgetMessages : pageMessages;
        appendBubble(messagesEl, "user", text);

        const typingId = "typing-" + target + "-" + Date.now();
        appendBubble(messagesEl, "bot", "...", typingId);

        try {
            const res = await apiAuth("POST", `/api/ai/chat?business_id=${ACTIVE_BUSINESS_ID}`, { message: text });
            const typingEl = document.getElementById(typingId);
            if (typingEl) typingEl.remove();

            if (res && res.reply) {
                appendBubble(messagesEl, "bot", res.reply);
            } else {
                appendBubble(messagesEl, "bot", "Sorry, I encountered an issue analyzing your request.");
            }
        } catch (err) {
            const typingEl = document.getElementById(typingId);
            if (typingEl) typingEl.remove();
            appendBubble(messagesEl, "bot", "Network error. Please try again.");
        }
    }

    function appendBubble(container, sender, text, id = null) {
        const wrapper = document.createElement("div");
        wrapper.className = `chat-msg ${sender}`;
        if (id) wrapper.id = id;
       
        let htmlText = esc(text);
        htmlText = htmlText.replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>");
        htmlText = htmlText.replace(/\*(.*?)\*/g, "<em>$1</em>");
       
        if (sender === "bot" && text !== "...") {
            wrapper.innerHTML = `
                <div style="display: flex; flex-direction: column; align-items: flex-start; max-width: 80%;">
                    <div class="msg-bubble">${htmlText}</div>
                    <div class="chat-msg-actions" style="display: flex; gap: 0.6rem; margin-top: 0.25rem; margin-left: 0.5rem;">
                        <button class="chat-action-btn like" onclick="handleFeedback(this, 'like')" title="Good response" style="background: none; border: none; cursor: pointer; padding: 0.2rem; display: flex; align-items: center; justify-content: center; color: var(--text-muted); transition: var(--transition);">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3"></path></svg>
                        </button>
                        <button class="chat-action-btn dislike" onclick="handleFeedback(this, 'dislike')" title="Bad response" style="background: none; border: none; cursor: pointer; padding: 0.2rem; display: flex; align-items: center; justify-content: center; color: var(--text-muted); transition: var(--transition);">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3zm7-13h3a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-3"></path></svg>
                        </button>
                    </div>
                </div>`;
        } else {
            wrapper.innerHTML = `<div class="msg-bubble">${htmlText}</div>`;
        }
       
        container.appendChild(wrapper);
        container.scrollTop = container.scrollHeight;
    }
}

// Global feedback handler for AI chat responses
function handleFeedback(btn, type) {
    const parent = btn.parentElement;
    const buttons = parent.querySelectorAll(".chat-action-btn");
   
    buttons.forEach(b => {
        b.disabled = true;
        b.style.opacity = "0.5";
        b.style.cursor = "default";
    });
   
    const svg = btn.querySelector("svg");
    if (type === "like") {
        svg.setAttribute("fill", "var(--color-profit)");
        svg.setAttribute("stroke", "var(--color-profit)");
        showToast("Thanks for your positive feedback! 👍");
    } else {
        svg.setAttribute("fill", "var(--color-warning)");
        svg.setAttribute("stroke", "var(--color-warning)");
        showToast("Thanks for your feedback. We will improve our advisor. 👎");
    }
}