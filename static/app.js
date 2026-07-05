let selectedDocument = null;
let currentSessionId = null;
let pollInterval = null;

let authToken = sessionStorage.getItem("auth_token") || null;
let currentUsername = sessionStorage.getItem("auth_username") || null;
let activeAuthMode = "login"; // "login" or "signup"

// DOM Elements
const docList = document.getElementById("docList");
const docPreview = document.getElementById("docPreview");
const activeDocLabel = document.getElementById("activeDocLabel");
const runAuditBtn = document.getElementById("runAuditBtn");
const traceLog = document.getElementById("traceLog");
const traceStatus = document.getElementById("traceStatus");
const resultsBody = document.getElementById("resultsBody");
const hitlPanel = document.getElementById("hitlPanel");
const hitlRemediationsList = document.getElementById("hitlRemediationsList");
const approveBtn = document.getElementById("approveBtn");
const rejectBtn = document.getElementById("rejectBtn");
const receiptPanel = document.getElementById("receiptPanel");
const receiptContent = document.getElementById("receiptContent");
const fileUploadInput = document.getElementById("fileUploadInput");
const uploadStatus = document.getElementById("uploadStatus");

// Auth DOM Elements
const authOverlay = document.getElementById("authOverlay");
const tabLogin = document.getElementById("tabLogin");
const tabSignup = document.getElementById("tabSignup");
const authForm = document.getElementById("authForm");
const authUsernameInput = document.getElementById("authUsername");
const authPasswordInput = document.getElementById("authPassword");
const authError = document.getElementById("authError");
const authSubmitBtn = document.getElementById("authSubmitBtn");
const signOutBtn = document.getElementById("signOutBtn");
const userBadgeName = document.getElementById("userBadgeName");

// Custom authenticated fetch wrapper
async function authedFetch(url, options = {}) {
    if (!options.headers) {
        options.headers = {};
    }
    if (authToken) {
        options.headers["Authorization"] = `Bearer ${authToken}`;
    }
    
    try {
        const response = await fetch(url, options);
        if (response.status === 401) {
            handleLogoutState();
            throw new Error("Unauthorized");
        }
        return response;
    } catch (err) {
        if (err.message !== "Unauthorized") {
            console.error("Fetch error:", err);
        }
        throw err;
    }
}

// Initialization
document.addEventListener("DOMContentLoaded", async () => {
    // Check if token exists and verify it
    if (authToken) {
        try {
            const response = await fetch("/api/auth/me", {
                headers: { "Authorization": `Bearer ${authToken}` }
            });
            if (response.ok) {
                const data = await response.json();
                handleLoginSuccess(authToken, data.username);
            } else {
                handleLogoutState();
            }
        } catch (e) {
            handleLogoutState();
        }
    } else {
        handleLogoutState();
    }
    
    // Bind buttons
    runAuditBtn.addEventListener("click", startComplianceAudit);
    approveBtn.addEventListener("click", () => sendApproval(true));
    rejectBtn.addEventListener("click", () => sendApproval(false));
    signOutBtn.addEventListener("click", performSignOut);
    
    // Auth Tab toggles
    tabLogin.addEventListener("click", () => setAuthMode("login"));
    tabSignup.addEventListener("click", () => setAuthMode("signup"));
    
    // Auth Form Submit
    authForm.addEventListener("submit", handleAuthSubmit);

    // File Upload Input Change
    if (fileUploadInput) {
        fileUploadInput.addEventListener("change", handleFileUpload);
    }
});

function setAuthMode(mode) {
    activeAuthMode = mode;
    authError.classList.add("hidden");
    authError.textContent = "";
    
    if (mode === "login") {
        tabLogin.classList.add("active");
        tabSignup.classList.remove("active");
        authSubmitBtn.textContent = "Sign In";
        document.querySelector(".auth-subtitle").textContent = "Verify identity to access auditor agent dashboard";
    } else {
        tabSignup.classList.add("active");
        tabLogin.classList.remove("active");
        authSubmitBtn.textContent = "Create Account";
        document.querySelector(".auth-subtitle").textContent = "Register a new account to manage compliance workflows";
    }
}

async function handleAuthSubmit(e) {
    e.preventDefault();
    authError.classList.add("hidden");
    authError.textContent = "";
    
    const username = authUsernameInput.value.trim();
    const password = authPasswordInput.value;
    
    if (!username || !password) {
        showAuthError("Username and password are required.");
        return;
    }
    
    const url = activeAuthMode === "login" ? "/api/auth/login" : "/api/auth/signup";
    
    try {
        const response = await fetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username, password })
        });
        
        const data = await response.json();
        
        if (!response.ok) {
            showAuthError(data.detail || "Authentication request failed.");
            return;
        }
        
        if (activeAuthMode === "login") {
            handleLoginSuccess(data.token, data.username);
        } else {
            // After signup, automatically login
            setAuthMode("login");
            authUsernameInput.value = username;
            authPasswordInput.value = password;
            // Trigger login flow automatically
            const loginResponse = await fetch("/api/auth/login", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ username, password })
            });
            const loginData = await loginResponse.json();
            if (loginResponse.ok) {
                handleLoginSuccess(loginData.token, loginData.username);
            } else {
                showAuthError("Account created! Please sign in using your new credentials.");
            }
        }
    } catch (error) {
        console.error("Auth error:", error);
        showAuthError("Could not connect to the authentication server.");
    }
}

function showAuthError(msg) {
    authError.textContent = msg;
    authError.classList.remove("hidden");
}

function handleLoginSuccess(token, username) {
    authToken = token;
    currentUsername = username;
    sessionStorage.setItem("auth_token", token);
    sessionStorage.setItem("auth_username", username);
    
    userBadgeName.textContent = username;
    authOverlay.classList.add("hidden");
    
    // Clear password inputs
    authUsernameInput.value = "";
    authPasswordInput.value = "";
    authError.classList.add("hidden");
    
    // Load documents
    fetchDocuments();
}

function handleLogoutState() {
    authToken = null;
    currentUsername = null;
    sessionStorage.removeItem("auth_token");
    sessionStorage.removeItem("auth_username");
    
    userBadgeName.textContent = "Guest";
    authOverlay.classList.remove("hidden");
    
    // Reset dashboard elements to initial states
    selectedDocument = null;
    currentSessionId = null;
    stopPollingTrace();
    
    docList.innerHTML = '<div class="loading-spinner-small">Awaiting authentication...</div>';
    docPreview.innerHTML = '<p class="empty-state">Select a document from the list above to view its contents.</p>';
    activeDocLabel.textContent = "No document selected";
    runAuditBtn.setAttribute("disabled", "true");
    
    traceLog.innerHTML = `
        <div class="empty-state">
            <span class="giant-icon">🔍</span>
            <p>Select a document and start the audit to monitor the agent execution trace in real-time.</p>
        </div>
    `;
    traceStatus.textContent = "Idle";
    traceStatus.className = "status-indicator";
    
    resultsBody.innerHTML = `
        <div class="empty-state">
            <span class="giant-icon">📊</span>
            <p>Audit results and checklists will appear here after the workflow runs.</p>
        </div>
    `;
    
    if (fileUploadInput) fileUploadInput.value = "";
    if (uploadStatus) {
        uploadStatus.textContent = "";
        uploadStatus.classList.add("hidden");
    }
    
    hitlPanel.classList.add("hidden");
    receiptPanel.classList.add("hidden");
}

async function performSignOut() {
    if (authToken) {
        try {
            await fetch("/api/auth/logout", {
                method: "POST",
                headers: { "Authorization": `Bearer ${authToken}` }
            });
        } catch (e) {
            console.error("Error calling logout endpoint:", e);
        }
    }
    handleLogoutState();
}

// Fetch sample documents list
async function fetchDocuments() {
    try {
        const response = await authedFetch("/api/documents");
        const documents = await response.json();
        
        if (documents.length === 0) {
            docList.innerHTML = '<p class="empty-state">No documents found.</p>';
            return;
        }
        
        docList.innerHTML = "";
        documents.forEach(doc => {
            const item = document.createElement("div");
            item.className = "doc-item";
            item.innerHTML = `
                <div class="doc-name">📄 ${doc.name}</div>
                <div class="doc-preview-snippet">${doc.preview.substring(0, 80)}...</div>
            `;
            item.addEventListener("click", () => selectDocument(doc, item));
            docList.appendChild(item);
        });
    } catch (error) {
        console.error("Error fetching documents:", error);
        docList.innerHTML = '<p class="empty-state">Error loading documents.</p>';
    }
}

// Select document from sidebar
function selectDocument(doc, element) {
    selectedDocument = doc;
    
    // Update active class
    document.querySelectorAll(".doc-item").forEach(item => item.classList.remove("active"));
    element.classList.add("active");
    
    // Update labels and preview
    activeDocLabel.textContent = `Selected: ${doc.name}`;
    docPreview.textContent = doc.preview || "No content available.";
    
    // Enable Run Audit button
    runAuditBtn.removeAttribute("disabled");
}

// Start Audit workflow run
async function startComplianceAudit() {
    if (!selectedDocument) return;
    
    // Reset Dashboard Panels
    traceLog.innerHTML = "";
    resultsBody.innerHTML = '<div class="loading-spinner"></div><p style="text-align:center;margin-top:12px;">Running multi-agent audit checks...</p>';
    hitlPanel.classList.add("hidden");
    receiptPanel.classList.add("hidden");
    
    traceStatus.textContent = "Running";
    traceStatus.className = "status-indicator running";
    
    try {
        const response = await authedFetch("/api/audit", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ file_path: selectedDocument.path })
        });
        
        const data = await response.json();
        currentSessionId = data.session_id;
        
        // Start polling for real-time trace events
        startPollingTrace();
        
        if (data.status === "AWAITING_APPROVAL") {
            // Keep polling for a bit to grab initial logs, then display approval pane
            setTimeout(() => {
                stopPollingTrace();
                traceStatus.textContent = "Awaiting HITL Approval";
                traceStatus.className = "status-indicator awaiting";
                showHitlPanel(data.remediations);
            }, 1500);
        } else if (data.status === "COMPLETED") {
            setTimeout(completeAudit, 1500);
        } else if (data.status === "FAILED") {
            stopPollingTrace();
            traceStatus.textContent = "Failed";
            traceStatus.className = "status-indicator";
            resultsBody.innerHTML = `<div class="empty-state"><span class="giant-icon">❌</span><p>Audit Failed: ${data.error}</p></div>`;
        }
    } catch (error) {
        console.error("Error running audit:", error);
        resultsBody.innerHTML = '<div class="empty-state"><p>Error running compliance audit server checks.</p></div>';
    }
}

// Poll trace logs
function startPollingTrace() {
    if (pollInterval) clearInterval(pollInterval);
    
    pollInterval = setInterval(async () => {
        if (!currentSessionId) return;
        
        try {
            const response = await authedFetch(`/api/audit/status/${currentSessionId}`);
            const data = await response.json();
            
            renderTraceLog(data.timeline);
        } catch (error) {
            console.error("Error polling trace logs:", error);
        }
    }, 1000);
}

function stopPollingTrace() {
    if (pollInterval) {
        clearInterval(pollInterval);
        pollInterval = null;
    }
}

// Render Trace events
function renderTraceLog(timeline) {
    if (!timeline || timeline.length === 0) return;
    
    traceLog.innerHTML = "";
    
    timeline.forEach(step => {
        const stepDiv = document.createElement("div");
        stepDiv.className = `trace-step ${step.author}`;
        
        let contentHtml = `
            <div class="trace-author ${step.author}">${step.author}</div>
            <div class="trace-content">${step.text}</div>
        `;
        
        // If the step has structured outputs
        if (step.output) {
            contentHtml += `
                <pre class="trace-output-json">${JSON.stringify(step.output, null, 2)}</pre>
            `;
        }
        
        // If the step called tools (not setup response)
        if (step.function_calls && step.function_calls.length > 0) {
            step.function_calls.forEach(fc => {
                contentHtml += `
                    <div class="trace-content" style="color:var(--color-warning);margin-top:6px;font-family:monospace;font-size:11px;">
                        🛠️ Tool Call: ${fc.name}(${JSON.stringify(fc.args)})
                    </div>
                `;
            });
        }
        
        stepDiv.innerHTML = contentHtml;
        traceLog.appendChild(stepDiv);
    });
    
    // Auto-scroll trace log container
    traceLog.scrollTop = traceLog.scrollHeight;
}

// Render HITL panel with remediations list
function showHitlPanel(remediations) {
    hitlRemediationsList.innerHTML = "";
    remediations.forEach(rem => {
        const item = document.createElement("div");
        item.className = "hitl-item";
        item.innerHTML = `<span>⚡</span> <span>${rem}</span>`;
        hitlRemediationsList.appendChild(item);
    });
    hitlPanel.classList.remove("hidden");
    
    // Render draft report in results body
    resultsBody.innerHTML = `
        <div class="audit-report-container">
            <div class="report-header-badge failed">❌ AUDIT FAILED - REMEDIATIONS REQUIRED</div>
            <p>The auditor agents completed document checks and suggested compliance remediations. Please review the actions in the orange panel and Approve or Reject the remediations.</p>
        </div>
    `;
}

// Send Human decision
async function sendApproval(approved) {
    hitlPanel.classList.add("hidden");
    resultsBody.innerHTML = '<div class="loading-spinner"></div><p style="text-align:center;margin-top:12px;">Applying validation decision...</p>';
    
    traceStatus.textContent = "Resuming";
    traceStatus.className = "status-indicator running";
    
    startPollingTrace();
    
    try {
        const response = await authedFetch("/api/approve", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ session_id: currentSessionId, approved: approved })
        });
        
        const data = await response.json();
        
        if (data.status === "COMPLETED") {
            setTimeout(completeAudit, 1500);
        } else if (data.status === "AWAITING_APPROVAL") {
            // Suspended again
            setTimeout(() => {
                stopPollingTrace();
                traceStatus.textContent = "Awaiting HITL Approval";
                traceStatus.className = "status-indicator awaiting";
                showHitlPanel(data.remediations);
            }, 1000);
        }
    } catch (error) {
        console.error("Error sending approval:", error);
        resultsBody.innerHTML = '<div class="empty-state"><p>Error submitting approval to server.</p></div>';
    }
}

// Finalize Audit results
async function completeAudit() {
    stopPollingTrace();
    traceStatus.textContent = "Completed";
    traceStatus.className = "status-indicator completed";
    
    try {
        // Fetch final trace state
        const statusResponse = await authedFetch(`/api/audit/status/${currentSessionId}`);
        const statusData = await statusResponse.json();
        renderTraceLog(statusData.timeline);
        
        // Find ConciergeAgent final report
        const conciergeEvents = statusData.timeline.filter(e => e.author === "ConciergeAgent" && e.text);
        const finalReportText = conciergeEvents.length > 0 ? conciergeEvents[conciergeEvents.length - 1].text : "";
        
        if (finalReportText) {
            resultsBody.innerHTML = `
                <div class="audit-report-container">
                    ${parseMarkdown(finalReportText)}
                </div>
            `;
        } else {
            resultsBody.innerHTML = '<div class="empty-state"><span class="giant-icon">✅</span><p>Audit Completed successfully with no reports generated.</p></div>';
        }
        
        // Check for receipt and render it
        const receiptResponse = await authedFetch("/api/receipt");
        const receipt = await receiptResponse.json();
        if (receipt) {
            receiptContent.textContent = JSON.stringify(receipt, null, 2);
            receiptPanel.classList.remove("hidden");
        }
    } catch (error) {
        console.error("Error finalizing audit:", error);
    }
}

// Simple markdown parsing to HTML utility
function parseMarkdown(text) {
    if (!text) return "";
    let lines = text.split("\n");
    let html = "";
    let inTable = false;
    
    for (let line of lines) {
        line = line.trim();
        if (!line) {
            if (inTable) {
                html += "</tbody></table>";
                inTable = false;
            }
            continue;
        }
        
        // Headings
        if (line.startsWith("# ")) {
            html += `<h3 style="margin-top:16px;margin-bottom:8px;border-bottom:1px solid var(--border-color);padding-bottom:4px;">${line.substring(2)}</h3>`;
            continue;
        } else if (line.startsWith("## ")) {
            html += `<h4 style="margin-top:14px;margin-bottom:6px;">${line.substring(3)}</h4>`;
            continue;
        } else if (line.startsWith("### ")) {
            html += `<h5 style="margin-top:12px;margin-bottom:4px;">${line.substring(4)}</h5>`;
            continue;
        }
        
        // Dividers
        if (line.startsWith("---") || line.startsWith("***")) {
            html += `<hr style="border:none;border-top:1px solid var(--border-color);margin:16px 0;">`;
            continue;
        }
        
        // Tables
        if (line.startsWith("|")) {
            let cells = line.split("|").map(c => c.trim()).filter((c, idx, arr) => idx > 0 && idx < arr.length - 1);
            if (line.includes("---")) {
                continue;
            }
            if (!inTable) {
                inTable = true;
                html += '<table class="report-table"><thead><tr>';
                for (let cell of cells) {
                    html += `<th>${cell}</th>`;
                }
                html += '</tr></thead><tbody>';
            } else {
                html += '<tr>';
                for (let cell of cells) {
                    let content = cell;
                    if (cell.includes("✅") || cell.includes("Passed") || cell.includes("Pass")) {
                        content = '<span class="report-status-icon" style="color:var(--color-success)">✅</span> Passed';
                    } else if (cell.includes("❌") || cell.includes("Failed") || cell.includes("Fail") || cell.includes("🔴")) {
                        content = '<span class="report-status-icon" style="color:var(--color-danger)">❌</span> Failed';
                    }
                    html += `<td>${content}</td>`;
                }
                html += '</tr>';
            }
            continue;
        } else if (inTable) {
            html += "</tbody></table>";
            inTable = false;
        }
        
        // Checklist Checkboxes
        if (line.startsWith("- [ ]") || line.startsWith("- [x]")) {
            let checked = line.startsWith("- [x]");
            let content = line.substring(5).trim();
            html += `<div class="hitl-item" style="margin-top:6px;display:flex;align-items:center;gap:8px;"><input type="checkbox" disabled ${checked ? "checked" : ""}> <span style="font-size:13px;">${content}</span></div>`;
            continue;
        }
        
        // Markdown list items
        if (line.startsWith("* ") || line.startsWith("- ")) {
            let content = line.substring(2).trim();
            html += `<p style="margin-left:12px;margin-top:4px;">• ${content}</p>`;
            continue;
        }
        
        // Bold / Italics / Code replacement
        let formattedLine = line
            .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")
            .replace(/\*(.*?)\*/g, "<em>$1</em>")
            .replace(/`(.*?)`/g, "<code style='background:rgba(255,255,255,0.06);padding:2px 4px;border-radius:4px;font-family:monospace;font-size:11px;'>$1</code>");
            
        html += `<p style="margin-bottom:8px;font-size:13px;line-height:1.6;color:var(--text-secondary);">${formattedLine}</p>`;
    }
    
    if (inTable) {
        html += "</tbody></table>";
    }
    
    return html;
}

async function handleFileUpload(e) {
    const file = e.target.files[0];
    if (!file) return;
    
    uploadStatus.classList.remove("hidden");
    uploadStatus.className = "upload-status";
    uploadStatus.textContent = "Uploading...";
    
    const formData = new FormData();
    formData.append("file", file);
    
    try {
        const response = await fetch("/api/upload", {
            method: "POST",
            headers: {
                "Authorization": `Bearer ${authToken}`
            },
            body: formData
        });
        
        const data = await response.json();
        
        if (response.ok) {
            uploadStatus.textContent = "Upload successful!";
            uploadStatus.className = "upload-status success";
            
            // Refresh list of documents
            await fetchDocuments();
            
            // Clear input
            fileUploadInput.value = "";
            
            // Hide status after 3 seconds
            setTimeout(() => {
                uploadStatus.classList.add("hidden");
            }, 3000);
        } else {
            uploadStatus.textContent = data.detail || "Upload failed.";
            uploadStatus.className = "upload-status error";
        }
    } catch (error) {
        console.error("Upload error:", error);
        uploadStatus.textContent = "Connection error.";
        uploadStatus.className = "upload-status error";
    }
}

