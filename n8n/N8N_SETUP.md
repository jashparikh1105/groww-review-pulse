# n8n setup — MCP Server with two tools (Google Docs + Gmail draft)

You build ONE workflow in n8n Cloud. It starts with an **MCP Server Trigger** and has two **tool** nodes
attached under it. The Streamlit app calls these tools only after you click **Approve**.

```
[MCP Server Trigger]  (Bearer auth)
        │ Tools
        ├── append_to_doc       = Google Docs Tool  → Update document → Insert text at end of body
        └── create_email_draft  = Gmail Tool        → Draft → Create (never sends)
```

## 0. Prepare the Google Doc (1 min)
1. Open https://docs.google.com → **Blank document**.
2. Name it **Groww Weekly Pulse — Notes**.
3. Type a first line, e.g. `Weekly Pulse Log` (so the doc isn't empty).
4. Copy the URL from the address bar (looks like `https://docs.google.com/document/d/1AbC.../edit`).

## 1. Create the workflow
1. n8n Cloud → **Overview → Create Workflow** (or **+** → Workflow).
2. Rename it (top-left): **Groww Pulse — MCP Server**.

## 2. Add the MCP Server Trigger
1. Click **Add first step** → search **MCP Server Trigger** → select it.
2. **Authentication:** choose **Bearer Auth** → **Credential: Create new**.
   - **Bearer Token:** a long random string, e.g. `groww-pulse-7f3k9q2m8x1z` (save it — this is `MCP_BEARER_TOKEN`).
   - Save the credential.
3. Leave **Path** as generated.
4. Note the two URLs at the top of the node: **Test URL** and **Production URL**.
   We will use the **Production URL** (this is `MCP_SERVER_URL`).
5. Close the node.

## 3. Tool 1 — Google Docs (append to doc)
1. Under the trigger, click the **+** on the **Tools** connector → search **Google Docs** → choose **Google Docs Tool**.
2. **Credential:** **Create new** → **Sign in with Google** → choose your personal Gmail → **Allow**.
3. **Tool Description:** `Set Manually` → `Append the weekly product pulse entry to the end of the notes document.`
4. **Resource:** Document · **Operation:** Update.
5. **Doc ID or URL:** paste the Google Doc URL from step 0.
6. **Actions → Add Action:**
   - **Object:** Text
   - **Action:** Insert
   - **Insert Segment:** Body
   - **Insert Location:** At end of specific position (end of the body)
   - **Text:** click the small **✨ (Let the model define this parameter)** button next to the field.
     n8n fills it with `{{ $fromAI('Text', ...) }}` — the app will send the entry text into it.
7. Rename the node (double-click its title) to **append_to_doc**. Close.

## 4. Tool 2 — Gmail (create draft)
1. Click **+** on **Tools** again → search **Gmail** → choose **Gmail Tool**.
2. **Credential:** **Create new** → **Sign in with Google** → same Gmail → **Allow** (tick all permission boxes).
3. **Tool Description:** `Set Manually` → `Create a Gmail draft (do not send) with the given subject and body.`
4. **Resource:** Draft · **Operation:** Create.
5. **Subject:** click **✨** (let the model define).
6. **Email Type:** Text.
7. **Message:** click **✨** (let the model define).
8. Optional: **Options → Add option → To Email** → type your own email address (so the draft is addressed).
9. Rename the node to **create_email_draft**. Close.

## 5. Save and activate
1. Click **Save** (Ctrl+S).
2. Turn the workflow **Active** (toggle top-right; in newer n8n it is the **Publish** button).
3. Open the MCP Server Trigger again and copy the **Production URL**.

## 6. Put the values into the app
Local `.env` and Streamlit Cloud **Secrets**:
```
MCP_SERVER_URL   = <Production URL from step 5>
MCP_BEARER_TOKEN = <token from step 2>
GOOGLE_DOC_URL   = <doc URL from step 0>
DRAFT_TO_EMAIL   = <your email>        (optional)
APPROVER_PASSCODE = <any passcode you choose>
```

## 7. Test
- Run the app → **Run analysis** → tick the checkbox → passcode → **Approve & run MCP actions**.
- In n8n → **Executions** you will see the MCP calls.
- Open the Google Doc (new entry at the bottom) and Gmail → **Drafts** (new draft, not sent).

---

## Plan B (only if MCP connection fails): Webhook workflow
1. New workflow **Groww Pulse — Webhook**.
2. **Webhook** node: Method `POST`, Authentication `Header Auth` (Name `Authorization`, Value `Bearer <same token>`),
   Respond `Using 'Respond to Webhook' Node`.
3. **Google Docs** node (not Tool): Update → Insert text at end of body → Text: `{{ $json.body.doc_text }}`.
4. **Gmail** node: Draft → Create → Subject `{{ $('Webhook').item.json.body.subject }}`,
   Message `{{ $('Webhook').item.json.body.body }}`.
5. **Respond to Webhook**: Respond With `Text` → `Saved to doc and Gmail draft created`.
6. Activate → copy the **Production URL** → set `N8N_WEBHOOK_URL` and leave `MCP_SERVER_URL` empty.
