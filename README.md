# Groww Review Pulse — Reviews → Weekly Product Pulse + Fee Explainer (MCP, approval-gated)

An AI workflow for **Groww** that turns raw Google Play reviews into:
1. a **weekly internal product pulse** (≤250 words) for the product team, and
2. a **standardized fee explanation** (≤6 bullets, 2 official links, "Last checked") for support,

then — **only after a human approves** — logs both to a **Google Doc** and creates a **Gmail draft** through an
**n8n MCP server**.

- **Live app:** https://groww-review-pulse-jash-parikh.streamlit.app
- **Approver passcode (for reviewers):** `jash1105` — click *Load last saved run*, scroll to Step 4, enter any name + this passcode, tick the box, Approve.

### Proof of the approved MCP run
| Approval step in the app | Entry appended to Google Doc |
|---|---|
| ![Approval step](docs/screenshots/approval_step.png) | ![Google Doc entry](docs/screenshots/google_doc_entry.png) |

| Gmail draft created (not sent) | n8n MCP Server workflow |
|---|---|
| ![Gmail draft](docs/screenshots/gmail_draft.png) | ![n8n workflow](docs/screenshots/n8n_workflow.png) |
- **Stack:** Python · Streamlit · scikit-learn (KMeans) · MiniLM embeddings · Groq LLM · MCP (Python SDK) · n8n Cloud · Google Docs · Gmail

---

## 1. Workflow

```
Google Play reviews (last 12 weeks)          scripts/fetch_reviews.py  → data/groww_reviews.csv
        │
STEP 1  Review intelligence                   src/clustering.py, src/insights.py
        • embed reviews (MiniLM) → KMeans, k = 3..5 (max 5 themes, best silhouette)
        • Groq names each cluster → rank by volume → top 3 themes (+ trend: last 2 weeks vs earlier)
        • 3 real quotes (verbatim review text, nearest to cluster centre, PII-masked)
        • fee confusion: keyword + confusion-cue scoring per fee type → Groq picks the most confused fee
        │
STEP 2  Weekly product pulse (≤250 words)     src/generate.py  (word limit enforced in code)
STEP 3  Fee explainer (≤6 bullets, 2 links)   src/generate.py  (facts ONLY from config/fee_knowledge.yaml)
        │
STEP 4  APPROVAL GATE (Streamlit app)         app.py — preview of both tool calls, reviewer checkbox,
        │                                     approver name + passcode, Approve / Reject buttons
        ▼  (only on Approve)
        MCP client (src/mcp_actions.py) ──► n8n "MCP Server Trigger"
                                              ├─ append_to_doc       → Google Docs (insert at end)
                                              └─ create_email_draft  → Gmail draft (never sent)
```

## 2. Where the MCP approval happens
In the app, **Step 4 — Approval gate**:
- Status starts as **"⏳ Pending human approval — nothing has been sent"**.
- "Preview exactly what will be sent" shows both MCP tool calls and their full arguments, plus the doc entry JSON.
- The approver must type a name, the **approver passcode**, and tick *"I have reviewed…"*.
- **Approve & run MCP actions** → the app connects to the n8n MCP server, lists its tools and calls
  `append_to_doc` then `create_email_draft`. **Reject** → nothing is sent.
- Every decision is written to an audit line (time, approver, status, subject).

## 3. Fee issue identified from reviews
<!-- FEE_ISSUE_START -->
**Brokerage on stock orders** — found in **11 reviews** (1.3% of 869), 2 of them with confusion words (hidden / extra / deducted / why …).

Users feel the brokerage fee is hidden or not clearly displayed, and that the amount charged is higher than expected or advertised, leading to surprise and frustration.

> “REALITY LOOT BY GROWW . ALL BROKERAGE APP TAKING ON INTRADAY AND EQUITY.05% OR 20 BUT GROWW TAKING .1% OR 20 WITHOUT PRIOR NOTICE. AFTER LISTING ON MARKET GROWW NOT LISTENING OF CLIENTS. …” — 1★
> “This app is cutting literally ₹200 brokerage per f&O Buy, Sell. I am counting from 11 Nov 2026 to 14 Nov, this app has already cut ₹4,000 brokerage in 20 orders. This is a Robbery app.” — 2★
> “Never use Groww for trading or investing, as it never display brokerage on screen of transaction, and in background it deduct huge amount. …” — 1★

Explainer: [`outputs/fee_explainer.md`](outputs/fee_explainer.md)
<!-- FEE_ISSUE_END -->

## 4. How to run (Windows)
```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
copy .env.example .env          # add GROQ_API_KEY (and later the n8n values)
python scripts/fetch_reviews.py # downloads Groww reviews → data/groww_reviews.csv
python run_pipeline.py          # Steps 1–3 → outputs/ (pulse, explainer, doc entry, email)
streamlit run app.py            # UI with the approval gate → http://localhost:8501
pytest -q                       # offline tests (incl. a real MCP round-trip against a local server)
```
n8n setup (MCP Server Trigger + Google Docs + Gmail tools): see [`n8n/N8N_SETUP.md`](n8n/N8N_SETUP.md).
No n8n yet? `python scripts/local_mcp_server.py` starts a local MCP server with the same two tools
(writes to `outputs/notes_doc.md` and `outputs/email_drafts/`) — set `MCP_SERVER_URL=http://127.0.0.1:8765/mcp`.

### Secrets (`.env` locally, **Secrets** on Streamlit Cloud)
| Key | What |
|---|---|
| `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_FALLBACK_MODEL` | LLM (default `llama-3.3-70b-versatile`, fallback `openai/gpt-oss-20b`) |
| `MCP_SERVER_URL`, `MCP_BEARER_TOKEN` | n8n MCP Server Trigger production URL + bearer token |
| `APPROVER_PASSCODE` | required to approve on the public app |
| `GOOGLE_DOC_URL`, `DRAFT_TO_EMAIL` | link shown after approval / draft recipient |
| `N8N_WEBHOOK_URL` | optional Plan B (plain webhook instead of MCP) |

## 5. Deliverables
| Deliverable | File |
|---|---|
| Working prototype | Streamlit Cloud link above |
| Weekly product pulse | [`outputs/weekly_pulse.md`](outputs/weekly_pulse.md) |
| Fee explainer | [`outputs/fee_explainer.md`](outputs/fee_explainer.md) |
| Notes/Doc snippet (appended entry) | [`docs/screenshots/`](docs/screenshots/) + [`outputs/doc_entry.json`](outputs/doc_entry.json) |
| Email draft | [`outputs/email_draft.txt`](outputs/email_draft.txt) + screenshot in `docs/screenshots/` |
| Reviews CSV sample | [`data/groww_reviews.csv`](data/groww_reviews.csv) |
| Source list (4–6 URLs) | [`SOURCES.md`](SOURCES.md) |

## 6. Weekly pulse (latest run)
<!-- PULSE_START -->
## Groww Weekly Product Pulse — 02 Dec 2026
*Source: 869 Google Play reviews, 09 Sep 2026 – 01 Dec 2026 · avg 4.07★*

**Top themes**
1. **Withdrawal & Fund Issues** (32.0%, 2.13★, falling) — Delayed or missing withdrawals, account holds, unresponsive support.
2. **General Positive Experience** (30.2%, 4.07★, falling) — Praise for simplicity, UI, trading features; occasional complaints.
3. **User-Friendly Experience** (22.3%, 4.4★, steady) — App praised for ease of use, smooth performance, helpful features.

**What users say**
> "one of the worst app i am unable to withdraw its been more than week when i click on there is showing something went wrong when i contacted their supprot they told me to create ticket and told me they will reply me in 1 …" — 1★, Withdrawal & Fund Issues
> "Dear Groww Team,I am a regular user of your platform and appreciate how easy you have made investing. I want to share some feedback to help improve the app:What is great:Simple UI: The app is very easy to navigate, even …" — 5★, General Positive Experience
> "Very good app and easy to use and more functions than any other apps." — 5★, User-Friendly Experience

**Key observation:** Withdrawal & Fund Issues dominate with 32% share, 126 complaints, avg rating 2.13, dropping 3.3 points. Fee confusion appears in 11 reviews, 2 mention hidden brokerage.

**Action ideas**
1. Improve withdrawal processing speed to reduce delays.
2. Add clear brokerage fee disclosure on order confirmation screens.
3. Implement in-app support ticket escalation for unresolved withdrawal issues.

*(240 words)*
<!-- PULSE_END -->

## 7. Design choices
- **Clustering is mathematical, naming is LLM** → repeatable themes; the LLM can't invent a theme.
- **Quotes are verbatim** review text (only PII-masked/clipped), chosen near each cluster centre.
- **Fee facts come only from a verified knowledge file** with official Groww/SEBI links; the LLM only selects which
  facts answer the confusion. No numbers are generated by the model.
- **Controlled summarisation**: the LLM writes short pieces; layout, word limit and bullet limit are enforced in code.
- **Privacy**: no reviewer names are stored; emails/phones/PAN/long numbers in review text are masked.
- **Safety**: drafts are never sent; actions need passcode + checkbox + click; Reject sends nothing.

## 8. Known limits
- Google Play reviews only (English, India store); balanced sample of up to 120 reviews per week.
- Themes reflect review text, not verified incident data; trend uses review share, not absolute volume.
- Fee facts are as of the "Last checked" date — re-verify `config/fee_knowledge.yaml` against the official pages.
- Free Groq tier has rate limits; the app retries and falls back to a second model, then to a template.
- Streamlit Community Cloud apps sleep after inactivity; the first load can take ~30 s.
