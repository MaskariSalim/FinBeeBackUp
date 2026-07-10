// ============================================================
// FinSmart — Authentication & User Onboarding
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
        handleLoginResponse(res);
    });

    document.getElementById("mfa-verify-form").addEventListener("submit", async e => {
        e.preventDefault();
        const btn = document.getElementById("mfa-verify-btn");
        btn.textContent = "Verifying..."; btn.disabled = true;
        const res = await api("POST", "/api/auth/2fa/verify", {
            mfa_token: PENDING_MFA_TOKEN,
            code: document.getElementById("mfa-verify-code").value.trim()
        });
        btn.textContent = "Verify & Sign In"; btn.disabled = false;
        if (res && res.access_token) {
            PENDING_MFA_TOKEN = null;
            TOKEN = res.access_token;
            localStorage.setItem("finbee_token", TOKEN);
            await verifyAndEnterApp();
        }
    });

    document.getElementById("mfa-resend-code").addEventListener("click", async e => {
        e.preventDefault();
        const link = document.getElementById("mfa-resend-code");
        const originalText = link.textContent;
        link.textContent = "Sending...";
        const res = await api("POST", `/api/auth/2fa/resend?mfa_token=${encodeURIComponent(PENDING_MFA_TOKEN)}`, null);
        link.textContent = res ? "Code resent!" : originalText;
        setTimeout(() => { link.textContent = originalText; }, 3000);
    });

    document.getElementById("mfa-back-to-login").addEventListener("click", e => {
        e.preventDefault();
        PENDING_MFA_TOKEN = null;
        toggleAuthPanel("login");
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
            handleLoginResponse(loginRes);
        }
    });

    setupUserProfileForm();
}

// Shared by both the login form and the post-registration auto-login:
// every account goes through the emailed code, every time — no exceptions.
function handleLoginResponse(res) {
    if (!res) return;

    if (res.mfa_required) {
        PENDING_MFA_TOKEN = res.mfa_token;
        toggleAuthPanel("mfa-verify");
        document.getElementById("mfa-verify-code").value = "";
        document.getElementById("mfa-verify-code").focus();
        return;
    }

    // Should not normally happen since 2FA is mandatory, but handled defensively.
    if (res.access_token) {
        TOKEN = res.access_token;
        localStorage.setItem("finbee_token", TOKEN);
        verifyAndEnterApp();
    }
}

function toggleAuthPanel(panel) {
    document.getElementById("login-form-wrap").style.display = panel === "login" ? "block" : "none";
    document.getElementById("register-form-wrap").style.display = panel === "register" ? "block" : "none";
    document.getElementById("mfa-verify-form-wrap").style.display = panel === "mfa-verify" ? "block" : "none";
}

async function verifyAndEnterApp() {
    const profile = await apiAuth("GET", "/api/auth/me");
    if (!profile || !profile.id) {
        TOKEN = null; localStorage.removeItem("finbee_token");
        document.getElementById("auth-overlay").style.display = "flex";
        return;
    }
    USER_PROFILE = profile;

    if (!USER_PROFILE.onboarding_complete) {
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
    
    // Display country, currency and active role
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

    populateUserProfileFields();
}

function logout() {
    TOKEN = null; USER_PROFILE = null;
    localStorage.removeItem("finbee_token");
    localStorage.removeItem("finbee_active_business_id");
    document.getElementById("app-container").style.display = "none";
    document.getElementById("auth-overlay").style.display = "flex";
    toggleAuthPanel("login");
}

// ============================================================
// CONVERSATIONAL ONBOARDING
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
        pushBotMessage(`What are your primary sources of income? (e.g. retail sales, software consulting, subscription fees)`);
        document.getElementById("onboard-answer").placeholder = "e.g. consulting, product sales";
    }
    else if (onboardStep === 3) {
        onboardAnswers["income_sources"] = answer;
        onboardStep = 4;
        pushBotMessage(`What are your major categories of expenses? (e.g. office rent, employee salaries, raw materials)`);
        document.getElementById("onboard-answer").placeholder = "e.g. rent, salaries, inventory";
    }
    else if (onboardStep === 4) {
        onboardAnswers["major_expenses"] = answer;
        onboardStep = 5;
        pushBotMessage(`Do you have an approximate monthly budget target for your expenses? (Enter a number in ${cur}, or type "none")`);
        document.getElementById("onboard-answer").placeholder = "e.g. 2000";
    }
    else if (onboardStep === 5) {
        const budgetVal = answer.toLowerCase() === "none" ? 0.0 : parseFloat(answer);
        onboardAnswers["monthly_budget"] = isNaN(budgetVal) ? 0.0 : budgetVal;
        onboardStep = 6;
        pushBotMessage(`Are you currently registered for VAT? (Yes or No)`);
        document.getElementById("onboard-answer").placeholder = "e.g. Yes";
    }
    else if (onboardStep === 6) {
        const isVat = answer.toLowerCase().startsWith("y") || answer.includes("نعم");
        onboardAnswers["vat_registered"] = isVat;
        
        if (isVat) {
            onboardStep = 7;
            pushBotMessage(`What is your VAT Registration Number? (or type Skip)`);
            document.getElementById("onboard-answer").placeholder = "e.g. OM1029384756";
        } else {
            onboardAnswers["vat_number"] = null;
            onboardStep = 8;
            pushBotMessage(`Do you own any physical assets for the business (like laptops, vehicles, machinery, or office equipment)? If yes, what is their total value? (Enter a number in ${cur}, or type "none")`);
            document.getElementById("onboard-answer").placeholder = "e.g. 2500";
        }
    } 
    else if (onboardStep === 7) {
        onboardAnswers["vat_number"] = answer.toLowerCase() === "skip" ? null : answer;
        onboardStep = 8;
        pushBotMessage(`Do you own any physical assets for the business (like laptops, vehicles, machinery, or office equipment)? If yes, what is their total value? (Enter a number in ${cur}, or type "none")`);
        document.getElementById("onboard-answer").placeholder = "e.g. 2500";
    } 
    else if (onboardStep === 8) {
        const faVal = answer.toLowerCase() === "none" ? 0.0 : parseFloat(answer);
        onboardAnswers["fixed_assets"] = isNaN(faVal) ? 0.0 : faVal;
        onboardStep = 9;
        pushBotMessage(`Does the business have any outstanding bank loans or borrowed money? If yes, how much do you currently owe? (Enter a number in ${cur}, or type "none")`);
        document.getElementById("onboard-answer").placeholder = "e.g. 5000";
    }
    else if (onboardStep === 9) {
        const loanVal = answer.toLowerCase() === "none" ? 0.0 : parseFloat(answer);
        onboardAnswers["long_term_loans"] = isNaN(loanVal) ? 0.0 : loanVal;
        onboardStep = 10;
        pushBotMessage(`Do your clients or customers currently owe you any money for products or services already delivered? If yes, what is the total amount? (Enter a number in ${cur}, or type "none")`);
        document.getElementById("onboard-answer").placeholder = "e.g. 1500";
    }
    else if (onboardStep === 10) {
        const arVal = answer.toLowerCase() === "none" ? 0.0 : parseFloat(answer);
        onboardAnswers["accounts_receivable"] = isNaN(arVal) ? 0.0 : arVal;
        onboardStep = 11;
        pushBotMessage(`Are there any unpaid bills that you currently owe to suppliers, rent, or vendors? If yes, what is the total outstanding amount? (Enter a number in ${cur}, or type "none")`);
        document.getElementById("onboard-answer").placeholder = "e.g. 800";
    }
    else if (onboardStep === 11) {
        const apVal = answer.toLowerCase() === "none" ? 0.0 : parseFloat(answer);
        onboardAnswers["accounts_payable"] = isNaN(apVal) ? 0.0 : apVal;
        onboardStep = 12;
        pushBotMessage(`Got it. How many months ago was your company founded?`);
        document.getElementById("onboard-answer").placeholder = "e.g. 12";
    }
    else if (onboardStep === 12) {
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
            onboardStep = 13;
            currentOnboardHistoryMonth = 1;
            pushBotMessage(`Perfect! Let's build a friendly baseline of your company's performance. Since you have ${months} months of history, we will enter the details for all of them.\n\nLet's start with **Month 1** (most recent month):\nWhat was your approximate revenue/sales? (Type 'none' or a number like 2400)`);
            document.getElementById("onboard-answer").placeholder = "e.g. 2400";
        }
    } 
    else if (onboardStep === 13) {
        const rev = answer.toLowerCase() === "none" ? 0.0 : (parseFloat(answer) || 0.0);
        historyMonthsData.push({ month: currentOnboardHistoryMonth, revenue: rev, expense: 0.0 });
        
        onboardStep = 14;
        pushBotMessage(`Month ${currentOnboardHistoryMonth}: And what were your approximate total costs/expenses for this month? (Type 'none' or a number like 1100)`);
        document.getElementById("onboard-answer").placeholder = "e.g. 1100";
    } 
    else if (onboardStep === 14) {
        const exp = answer.toLowerCase() === "none" ? 0.0 : (parseFloat(answer) || 0.0);
        historyMonthsData[historyMonthsData.length - 1].expense = exp;
        
        if (currentOnboardHistoryMonth < totalHistoryMonths) {
            currentOnboardHistoryMonth++;
            onboardStep = 13;
            pushBotMessage(`Got it. Let's move to **Month ${currentOnboardHistoryMonth}**:\nWhat was your approximate sales revenue?`);
            document.getElementById("onboard-answer").placeholder = "e.g. 2500";
        } else {
            finishOnboarding();
        }
    }
}

async function finishOnboarding() {
    pushBotMessage("Excellent work! Saving your company details and initializing your AI engines...");
    
    const onboardPayload = {
        starting_cash: onboardAnswers["starting_cash"] || 10000.0,
        industry: onboardAnswers["industry"] || "General",
        vat_registered: onboardAnswers["vat_registered"],
        vat_number: onboardAnswers["vat_number"],
        income_sources: onboardAnswers["income_sources"] || "Primary Business Sales",
        major_expenses: onboardAnswers["major_expenses"] || "Rent, Salaries, Inventory",
        monthly_budget: onboardAnswers["monthly_budget"] || 2000.0,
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
        localStorage.setItem("finbee_active_business_id", ACTIVE_BUSINESS_ID);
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
        localStorage.setItem("finbee_active_business_id", ACTIVE_BUSINESS_ID);

        // Generate starting balance transactions dated before history months
        const totalHistoryMonths = onboardAnswers["months_founded"] || 1;
        const onboardStartDate = new Date();
        onboardStartDate.setMonth(onboardStartDate.getMonth() - totalHistoryMonths - 1);

        // 1. Property, Plant & Equipment (Fixed Assets)
        const faVal = onboardAnswers["fixed_assets"] || 0;
        if (faVal > 0) {
            await apiAuth("POST", `/api/transactions?business_id=${ACTIVE_BUSINESS_ID}`, {
                title: "Starting Property, Plant & Equipment (Fixed Assets)",
                amount: faVal,
                transaction_type: "expense",
                category: "Fixed Assets (PPE)",
                vat_applicable: false,
                invoice_attached: true,
                partner_name: "Equipment Suppliers",
                reference_number: "START-PPE",
                payment_method: "Bank Transfer",
                status: "Paid",
                description: "Capitalized fixed assets from onboarding",
                created_at: onboardStartDate.toISOString()
            });
        }

        // 2. Long-Term Loans
        const loanVal = onboardAnswers["long_term_loans"] || 0;
        if (loanVal > 0) {
            await apiAuth("POST", `/api/transactions?business_id=${ACTIVE_BUSINESS_ID}`, {
                title: "Starting Long-Term Loan (Bank Debt)",
                amount: loanVal,
                transaction_type: "income",
                category: "Long-Term Loans",
                vat_applicable: false,
                invoice_attached: true,
                partner_name: "Financing Bank",
                reference_number: "START-LOAN",
                payment_method: "Bank Transfer",
                status: "Paid",
                description: "Onboarding outstanding bank loan balance",
                created_at: onboardStartDate.toISOString()
            });
        }

        // 3. Accounts Receivable (Money customers owe us)
        const arVal = onboardAnswers["accounts_receivable"] || 0;
        if (arVal > 0) {
            await apiAuth("POST", `/api/transactions?business_id=${ACTIVE_BUSINESS_ID}`, {
                title: "Starting Accounts Receivable (Outstanding Invoices)",
                amount: arVal,
                transaction_type: "income",
                category: "Sales",
                vat_applicable: onboardAnswers["vat_registered"],
                invoice_attached: true,
                partner_name: "Historical Clients",
                reference_number: "START-AR",
                payment_method: "Bank Transfer",
                status: "Pending",
                description: "Onboarding starting outstanding client balance",
                created_at: onboardStartDate.toISOString()
            });
        }

        // 4. Accounts Payable (Money we owe vendors)
        const apVal = onboardAnswers["accounts_payable"] || 0;
        if (apVal > 0) {
            await apiAuth("POST", `/api/transactions?business_id=${ACTIVE_BUSINESS_ID}`, {
                title: "Starting Accounts Payable (Outstanding Bills)",
                amount: apVal,
                transaction_type: "expense",
                category: "Rent & Utilities",
                vat_applicable: onboardAnswers["vat_registered"],
                invoice_attached: true,
                partner_name: "Historical Vendors",
                reference_number: "START-AP",
                payment_method: "Bank Transfer",
                status: "Pending",
                description: "Onboarding starting outstanding supplier balance",
                created_at: onboardStartDate.toISOString()
            });
        }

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
// PROFILE MANAGEMENT FORM BINDINGS
// ============================================================
function setupUserProfileForm() {
    const detailsForm = document.getElementById("profile-details-form");
    if (detailsForm) {
        detailsForm.addEventListener("submit", async e => {
            e.preventDefault();
            const payload = {
                username: document.getElementById("profile-username").value,
                email: document.getElementById("profile-email").value
            };
            const res = await apiAuth("PUT", "/api/auth/update", payload);
            if (res) {
                USER_PROFILE = res;
                if (res.access_token) {
                    TOKEN = res.access_token;
                    localStorage.setItem("finbee_token", TOKEN);
                }
                applyUserProfile();
                showToast("Profile details updated successfully!");
            }
        });
    }

    const pwForm = document.getElementById("change-password-form");
    if (pwForm) {
        pwForm.addEventListener("submit", async e => {
            e.preventDefault();
            const oldPw = document.getElementById("cp-old-password").value;
            const newPw = document.getElementById("cp-new-password").value;
            const confPw = document.getElementById("cp-confirm-password").value;

            if (newPw !== confPw) {
                showToast("New passwords do not match.", true);
                return;
            }

            const res = await apiAuth("POST", "/api/auth/change-password", {
                old_password: oldPw,
                new_password: newPw
            });
            if (res) {
                pwForm.reset();
                showToast("Password changed successfully!");
            }
        });
    }
}

function populateUserProfileFields() {
    if (!USER_PROFILE) return;
    const uInput = document.getElementById("profile-username");
    const eInput = document.getElementById("profile-email");
    const cInput = document.getElementById("profile-country");
    const curInput = document.getElementById("profile-currency");

    if (uInput) uInput.value = USER_PROFILE.username;
    if (eInput) eInput.value = USER_PROFILE.email;
    if (cInput) cInput.value = USER_PROFILE.country;
    if (curInput) curInput.value = USER_PROFILE.currency;

    const dName = document.getElementById("profile-display-name");
    const dEmail = document.getElementById("profile-display-email");
    if (dName) dName.textContent = USER_PROFILE.username;
    if (dEmail) dEmail.textContent = USER_PROFILE.email;

    // Dynamically calculate and set avatar initials
    const avatarEl = document.getElementById("profile-avatar-initials");
    if (avatarEl && USER_PROFILE.username) {
        const name = USER_PROFILE.username.trim();
        const parts = name.split(/\s+/);
        let initials = "";
        if (parts.length > 1) {
            initials = (parts[0][0] + parts[1][0]).toUpperCase();
        } else {
            initials = name.substring(0, 2).toUpperCase();
        }
        avatarEl.textContent = initials || "US";
    }
}