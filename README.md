# 🛡️ Concierge Compliance & Risk Auditor

An advanced AI-powered compliance auditor built on the **Google Agent Development Kit (ADK)** and **FastAPI**. The system orchestrates multiple AI agents to read, classify, and audit business documents (contracts, expense reports, and emails) against corporate policies with **Human-in-the-Loop (HITL)** approval verification.

---

## 🚀 Key Features

* **Multi-Agent Orchestration**: Powered by Gemini LLMs, the system routes documents to specialized auditors:
  * `RouterAgent`: Classifies input documents (Contract, Expense, or Email).
  * `ContractAuditorAgent`: Audits contracts against jurisdiction, Governing Law, and NDA guidelines.
  * `ExpenseAuditorAgent`: Reviews expenditures, verifies justification, and flags claims over \$500.
  * `EmailAuditorAgent`: Checks draft emails for professionalism and NDA secrecy leaks.
  * `ConciergeAgent`: Compiles structured logs into human-friendly reports.
* **FastMCP File Server**: Integrates a custom Model Context Protocol (MCP) server for secure local file reads.
* **Human-in-the-Loop Approval**: Suspends workflows when remediation is suggested, resuming only after explicit user confirmation.
* **Web Dashboard**: Modern dark-mode web dashboard featuring real-time activity trace streams, document previews, and an interactive approval panel.
* **Custom Document Uploads**: Upload your own `.txt` documents directly through the web UI.
* **Secure Auth**: Local session storage login/signup powered by pbkdf2-sha256 password hashing.

---

## 🛠️ Installation & Setup

1. **Activate Virtual Environment**:
   ```bash
   # Windows (PowerShell)
   .venv\Scripts\Activate.ps1
   
   # Windows (CMD)
   .venv\Scripts\activate.bat
   
   # macOS/Linux
   source .venv/bin/activate
   ```

2. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure Environment Variables**:
   Create a `.env` file in the root directory and add your API key:
   ```env
   GEMINI_API_KEY="your-gemini-api-key-here"
   ```

---

## 🏁 How to Run

### Option 1: Web Dashboard (FastAPI Backend)
To start the web server and open the UI dashboard:
```bash
python app.py
```
Open **[http://localhost:8000](http://localhost:8000)** in your browser.

### Option 2: CLI Command Line
To run the compliance pipeline directly in your terminal:
```bash
# Audit a draft contract
python main.py documents/draft_contract.txt

# Audit an expense report
python main.py documents/expense_report.txt

# Audit an unprofessional email
python main.py documents/unprofessional_email.txt
```

---

## 📂 Project Structure

```text
├── config/
│   └── agents.yaml          # AI Agent prompt profiles & guidelines
├── documents/               # Stored target files to audit
├── policies/                # Stored rulebook files for each category
├── schemas/
│   └── document_schemas.py  # Pydantic schemas (AuditReport, DocumentType, etc.)
├── static/                  # Web UI (HTML, CSS, JS)
├── tools/
│   └── file_mcp_server.py   # FastMCP local file access server
├── app.py                   # FastAPI backend server
├── main.py                  # CLI Workflow runner & Monkeypatch overrides
└── requirements.txt         # Project package requirements
```
