// ============================================================
// FinSmart — Transactions, VAT Calculations, OCR & CSV Import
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

// ============================================================
// OCR (INVOICE ANALYSIS)
// ============================================================
function setupOCR() {
    const dropzone = document.getElementById("ocr-dropzone");
    const fileInput = document.getElementById("ocr-file-input");

    if (dropzone && fileInput) {
        dropzone.addEventListener("dragover", e => { e.preventDefault(); dropzone.classList.add("drag-over"); });
        dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag-over"));
        dropzone.addEventListener("drop", e => { e.preventDefault(); dropzone.classList.remove("drag-over"); handleOCRFile(e.dataTransfer.files[0]); });
        fileInput.addEventListener("change", () => { if (fileInput.files[0]) handleOCRFile(fileInput.files[0]); });
    }
}

async function handleOCRFile(file) {
    if (!file) return;
    const preview = document.getElementById("ocr-preview");
    const status = document.getElementById("ocr-status");
    const saveBtn = document.getElementById("ocr-save-btn");
    const resultsEl = document.getElementById("ocr-result-fields");

    preview.style.display = "block";
    status.textContent = "🔍 AI analyzing document... ";
    resultsEl.innerHTML = "";
    saveBtn.style.display = "none";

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
                };
                
                const saveRes = await apiAuth("POST", `/api/transactions?business_id=${ACTIVE_BUSINESS_ID}`, payload);
                if (saveRes && saveRes.id) {
                    showToast("OCR transaction saved successfully!");
                    preview.style.display = "none";
                    await loadTransactions();
                    await refreshDashboard();
                }
            };
        } else {
            status.textContent = "❌ OCR extraction failed.";
            showToast("Failed to process receipt.", true);
        }
    } catch (err) {
        status.textContent = "❌ Network error.";
        showToast("Error uploading file.", true);
    }
}