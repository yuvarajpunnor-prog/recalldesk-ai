# RecallDesk AI

> **Customer Support That Never Forgets.**

RecallDesk AI is an intelligent, memory-first AI customer support platform built with **Python Flask**, **Hindsight Cloud** (persistent long-term AI memory), **Groq** (ultra-fast LLM inference), and **SQLite** (conversation transcripts).

Every time a customer returns—even days later or after a server restart—RecallDesk AI recalls their identity, business context, communication preferences, past technical issues, and prior resolutions before generating a personalized response.

---

## Key Features & Real-World Impact

- **Persistent Customer Memory (Hindsight Cloud):** Uses `retain()` and `recall()` from the official `hindsight-client` SDK so customer context survives across sessions and application restarts.
- **Strict Per-Customer Memory Isolation:** Every memory is tagged with `customer:<customer_id>` and queried with `tags_match="all_strict"`, guaranteeing zero cross-customer memory leakage while sharing a single configured `HINDSIGHT_BANK_ID`.
- **Personalized Groq Responses & Real-Time Triage:** Retrieved Hindsight memories are injected into Groq's prompt (`openai/gpt-oss-120b` by default with automatic model fallback) to return both a context-aware reply and structured ticket triage (Sentiment, Priority, Category, Recurring Issue Detection, and Recommended Next Action).
- **Transparent Memory & Analytics UI:** Judges can inspect recalled Hindsight memories per turn, monitor live `recall()` / `retain()` latency in the **Memory Activity Log**, view operational KPIs in **Analytics & Impact**, browse the **Hindsight Memory Vault**, and export a Markdown **Support Handoff Report** in one click.
- **Real-World Business Impact:** Eliminates repetitive "please explain your issue again" frustration, reduces average handle time (AHT), and improves first-contact resolution for small businesses and SaaS support teams.

---

## Project Architecture

```mermaid
flowchart LR
    UI["Dark SaaS Dashboard\n(HTML / CSS / JS)"] -->|"POST /api/chat"| API["Flask Backend\n(app.py)"]
    API -->|"1. recall(tags=['customer:ID'], tags_match='all_strict')"| HS["Hindsight Cloud\n(Memory Engine)"]
    HS -->|"Retrieved Memories"| API
    API -->|"2. Prompt + Recalled Memories"| GQ["Groq API\n(openai/gpt-oss-120b)"]
    GQ -->|"Personalized Reply"| API
    API -->|"3. retain(content, tags, metadata)"| HS
    API -->|"Save Transcript & Logs"| DB["SQLite\n(recalldesk.db)"]
    API -->|"Reply + Recalled Memories + Activity"| UI
```

### How Hindsight Is Used

1. **Before Generating Every Reply (`services/memory_service.py`):**
   - Calls `client.recall(bank_id=HINDSIGHT_BANK_ID, query=..., tags=[f"customer:{customer_id}"], tags_match="all_strict", include_entities=True)`.
   - Hindsight's multi-strategy retrieval (semantic, keyword, graph, and temporal) pulls relevant past facts, preferences, complaints, and resolutions for that customer ID.
2. **During LLM Generation (`services/llm_service.py`):**
   - Formats the retrieved Hindsight memories into Groq's system prompt alongside recent messages from the active session.
3. **After Generating the Reply (`services/memory_service.py`):**
   - Calls `client.retain(..., document_id=f"recalldesk-{customer_id}-{turn_id}", tags=[f"customer:{customer_id}", "channel:support"], retain_async=False)` so new customer facts and solutions are immediately persisted in Hindsight Cloud.
4. **Live Inspection (`GET /api/customers/<customer_id>/memories`):**
   - Calls `client.list_memories(...)` so the **Hindsight Memory Vault** tab displays persisted memories directly from Hindsight Cloud.

---

## Project Structure

```text
recalldesk-ai/
├── app.py                      # Flask server & REST API endpoints
├── requirements.txt            # Python dependencies
├── run.bat                     # One-click Windows launcher
├── .env.example                # Environment variable template
├── .gitignore                  # Protects .env, .venv, and local DB files
├── README.md                   # Documentation, architecture & pitch outline
├── services/
│   ├── __init__.py
│   ├── memory_service.py       # Hindsight Cloud recall(), retain(), list_memories()
│   ├── llm_service.py          # Groq chat completion & error handling
│   └── storage_service.py      # SQLite transcripts, sessions, and activity logs
├── templates/
│   └── index.html              # Dark SaaS dashboard UI
└── static/
    ├── style.css               # Responsive dark SaaS styling
    └── script.js               # Frontend state, chat, memory panels & telemetry
```

---

## Simple Setup Guide (Windows)

### Step 1: Get Your Free API Keys

1. **Groq API Key:** Sign in at [https://console.groq.com/keys](https://console.groq.com/keys), create an API key, and copy it.
2. **Hindsight Memory Engine (Two Seamless Options):**
   - **Option A — Free Local Hindsight Engine (Recommended, Zero Paid Credits, No Docker):**
     Set `HINDSIGHT_BASE_URL=http://127.0.0.1:8888`, `HINDSIGHT_BANK_ID=RecallDesk-Development`, and `HINDSIGHT_API_LLM_GROQ_SERVICE_TIER=on_demand`. When `app.py` starts, RecallDesk AI automatically boots the official `HindsightServer` (`hindsight-all`) with persistent embedded PostgreSQL + `pgvector` (`pg0`) powered by your free Groq key!
   - **Option B — Hindsight Cloud (`https://api.hindsight.vectorize.io`):**
     Sign in at [https://ui.hindsight.vectorize.io/](https://ui.hindsight.vectorize.io/), create a memory bank, ensure your organization has active credits, and set `HINDSIGHT_BASE_URL=https://api.hindsight.vectorize.io`, `HINDSIGHT_API_KEY=...`, and `HINDSIGHT_BANK_ID=...`.

### Step 2: Add Keys to `.env`

1. In the `recalldesk-ai` folder, copy `.env.example` and rename the copy to `.env` (or double-click `run.bat` once and it will create `.env` for you automatically).
2. Open `.env` in Notepad and paste your values:

```env
GROQ_API_KEY=gsk_your_groq_key_here
GROQ_MODEL=openai/gpt-oss-120b
HINDSIGHT_BASE_URL=http://127.0.0.1:8888
HINDSIGHT_BANK_ID=RecallDesk-Development
HINDSIGHT_API_KEY=
HINDSIGHT_API_LLM_GROQ_SERVICE_TIER=on_demand
```

> **Security Rule:** Never share `.env` publicly and never commit `.env` to GitHub.

### Step 3: Run the App

Double-click **`run.bat`** (or run in PowerShell):

```powershell
.\.venv\Scripts\python.exe app.py
```

Then open your browser to: **http://127.0.0.1:5000**

Click **Verify Live** in the bottom-left sidebar to confirm both **Hindsight Cloud** and **Groq LLM** show green `Connected` badges.

---

## Live Hackathon Demo Scenario (`customer_001`)

1. Ensure **`customer_001`** is selected in the left sidebar.
2. **First Conversation:**
   - Send (or click the Demo Prompt chip):
     > `My name is Rahul. I use your software for my small business. I prefer email support.`
   - Next, send a sample issue:
     > `Our invoice PDF export keeps crashing with Error 502 whenever we generate monthly GST reports.`
   - Observe the **Memory Activity Log** confirming Hindsight `RETAIN` stored the interaction.
3. **Simulate Returning Later (Persistence Test):**
   - Click **+ New Conversation** in the chat header (or close and restart `app.py` / `run.bat` completely!).
4. **Second Conversation:**
   - Send:
     > `I am having the same problem again.`
   - **What Judges See:**
     - **Retrieved Hindsight Memories** panel immediately displays Rahul's stored profile, email preference, and previous Error 502 GST invoice export issue pulled from Hindsight Cloud.
     - **RecallDesk AI** greets Rahul by name, acknowledges his small business and email support preference, and references the invoice PDF Error 502 issue without him repeating anything.
5. **Try Any New Customer:**
   - Enter a brand-new ID (e.g., `customer_002`) in the sidebar selector to prove memory isolation and live learning for any customer.

---

## Short Hackathon Presentation / Pitch Outline (3 Minutes)

1. **Hook (20s):** Customers hate repeating their name, setup, and past problems every time they contact support. Standard chatbots forget everything once a session ends.
2. **Solution (30s):** **RecallDesk AI — Customer Support That Never Forgets.** Every conversation is backed by Hindsight Cloud persistent memory and Groq's fast LLM inference.
3. **Architecture (30s):** Show the 3-step pipeline: `recall()` per customer ID → Groq personalized response → `retain()` to store new facts, complaints, preferences, and solutions.
4. **Live Demo (90s):** Run the `customer_001` (Rahul) two-conversation demo, restart the server or start a new conversation, and show the **Retrieved Hindsight Memories** panel proving genuine recall.
5. **Impact & Next Steps (10s):** Faster resolution, higher CSAT, and zero vendor lock-in—ready for SaaS teams today.

---

## GitHub Submission Checklist

- [ ] Confirm `.env` is **not** tracked (`git status` should never list `.env`).
- [ ] Confirm `.env.example` has all 4 required keys (`GROQ_API_KEY`, `HINDSIGHT_API_KEY`, `HINDSIGHT_BASE_URL`, `HINDSIGHT_BANK_ID`) with empty values.
- [ ] Confirm `recalldesk.db` and `.venv/` are ignored by `.gitignore`.
- [ ] Test a fresh start via `run.bat` and verify `http://127.0.0.1:5000` loads cleanly.
- [ ] Include screenshots or a short screen recording of the `customer_001` memory recall demo in your hackathon submission.
