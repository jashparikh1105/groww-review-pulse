"""Groww Review Pulse — Streamlit app.

Step 1 Review intelligence → Step 2 Weekly pulse → Step 3 Fee explainer → Step 4 APPROVAL → MCP actions (n8n)
Run locally:  streamlit run app.py
"""
from __future__ import annotations

import hashlib
import json

import pandas as pd
import streamlit as st

from src import generate, llm, mcp_actions
from src.config import get_config, path, secret
from src.pipeline import run as run_pipeline

st.set_page_config(page_title="Groww Review Pulse", page_icon="📊", layout="wide")
GREEN = "#00B386"
st.markdown(f"""
<style>
.block-container {{padding-top: 1.6rem; max-width: 1150px;}}
.step {{background:#E6FAF5;color:{GREEN};font-weight:700;padding:2px 10px;border-radius:999px;font-size:0.8rem;}}
.pill-wait {{background:#FFF6E5;color:#9A6400;padding:4px 12px;border-radius:999px;font-weight:600;}}
.pill-ok {{background:#E6FAF5;color:{GREEN};padding:4px 12px;border-radius:999px;font-weight:600;}}
.pill-no {{background:#FDECEA;color:#B42318;padding:4px 12px;border-radius:999px;font-weight:600;}}
blockquote {{border-left:3px solid {GREEN}; padding-left:10px; color:#44475B;}}
</style>""", unsafe_allow_html=True)

cfg = get_config()
ss = st.session_state
ss.setdefault("result", None)
ss.setdefault("approval", "pending")   # pending | approved | rejected
ss.setdefault("mcp_result", None)


@st.cache_data(show_spinner=False)
def cached_run(file_bytes: bytes | None, key: str) -> dict:
    import io
    return run_pipeline(file=io.BytesIO(file_bytes) if file_bytes else None, save=file_bytes is None)


def load_saved() -> dict | None:
    p = path("outputs/analysis.json")
    if not p.exists():
        return None
    r = json.loads(p.read_text(encoding="utf-8"))
    r["doc_text"] = generate.doc_text(r["doc_entry"])
    return r


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.markdown("### ⚙️ Setup")
    st.write(f"**Product:** {cfg['product']['name']} (Google Play)")
    st.write(("🟢" if llm.available() else "🔴") + f" Groq LLM: `{llm.models()[0]}`" if llm.available() else "🔴 Groq key missing (template mode)")
    conf = mcp_actions.configured()
    st.write(("🟢 n8n MCP server connected in settings" if conf["mcp"] else
              "🟡 n8n webhook fallback" if conf["webhook"] else "🔴 MCP server not configured"))
    st.divider()
    src_choice = st.radio("Reviews data", ["Bundled CSV (last 12 weeks)", "Upload a CSV"], index=0)
    upload = st.file_uploader("CSV with date, rating, text", type="csv") if src_choice == "Upload a CSV" else None
    st.divider()
    st.caption("Facts-only. Internal tool. No investment advice. Review text is PII-masked; nothing you approve is sent without the Approve click.")

# ------------------------------------------------------------------ header
st.title("📊 Groww Review Pulse")
st.write("Turns raw Play Store reviews into a **weekly internal product pulse** and a **standardized fee explanation**, "
         "then logs both to Google Docs and a Gmail draft through **n8n MCP — only after you approve**.")

c1, c2, _ = st.columns([1.3, 1.3, 3])
run_clicked = c1.button("▶ Run analysis", type="primary", use_container_width=True)
saved_clicked = c2.button("⚡ Load last saved run", use_container_width=True, help="Instant: loads outputs/analysis.json")

if run_clicked:
    data = upload.getvalue() if upload else None
    key = hashlib.md5(data).hexdigest() if data else "bundled"
    with st.spinner("Clustering reviews, naming themes, detecting fee confusion, writing outputs… (≈30–60 s)"):
        try:
            ss.result = cached_run(data, key)
            ss.approval, ss.mcp_result = "pending", None
        except Exception as e:  # noqa: BLE001
            st.error(f"Analysis failed: {e}")
if saved_clicked:
    ss.result = load_saved()
    ss.approval, ss.mcp_result = "pending", None
    if not ss.result:
        st.warning("No saved run yet — click Run analysis.")

r = ss.result
if not r:
    st.info("Click **Run analysis** to start. The bundled CSV contains recent public Groww reviews from Google Play.")
    st.stop()

ins, stats = r["insights"], r["stats"]

# ------------------------------------------------------------------ STEP 1
st.markdown('<span class="step">STEP 1</span> &nbsp;**Review intelligence**', unsafe_allow_html=True)
m = st.columns(4)
m[0].metric("Reviews analysed", stats["reviews"])
m[1].metric("Weeks covered", stats["weeks"], help=f"{stats['date_from']} – {stats['date_to']}")
m[2].metric("Average rating", f"{stats['avg_rating']} ★")
m[3].metric("Themes found", f"{len(ins['themes'])} (max 5)")

left, right = st.columns([1.25, 1])
with left:
    tdf = pd.DataFrame([{"Rank": t["rank"], "Theme": t["name"], "Reviews": t["count"], "Share %": t["share_pct"],
                         "Avg ★": t["avg_rating"], "Trend (last 2 wks)": f"{t['trend']['direction']} ({t['trend']['delta_pts']:+} pts)",
                         "Top": "⭐ Top 3" if t["rank"] <= 3 else ""} for t in ins["themes"]])
    st.dataframe(tdf, hide_index=True, use_container_width=True)
    st.caption(f"Clustering: {ins['clustering']['method']}, k={ins['clustering']['k']} "
               f"(silhouette {ins['clustering']['silhouette']}), {ins['clustering']['clustered_reviews']} reviews with ≥{cfg['reviews']['min_words_for_themes']} words.")
with right:
    st.bar_chart(pd.DataFrame({"Reviews": [t["count"] for t in ins["themes"]]}, index=[t["name"] for t in ins["themes"]]),
                 color=GREEN, horizontal=True)

st.markdown("**3 real user quotes** (verbatim, PII-masked)")
qcols = st.columns(3)
for col, q in zip(qcols, ins["quotes"]):
    col.markdown(f"> “{q['text']}”\n\n{q['rating']}★ · {q['date']} · *{q['theme']}*")

fee = ins["fee_issue"]
st.markdown("**Recurring fee/charge confusion**")
if fee:
    st.error(f"**{fee['label']}** — {fee['matching_reviews']} reviews ({fee['share_of_all_reviews_pct']}% of all), "
             f"{fee['with_confusion_words']} with confusion words. {fee['confusion_summary']}")
    with st.expander("Evidence reviews and other fee candidates"):
        for e in fee["evidence"]:
            st.markdown(f"- {e['rating']}★ — “{e['text']}”")
        st.dataframe(pd.DataFrame(fee["candidates"]), hide_index=True)
else:
    st.warning("No fee-related confusion found in this data set.")

st.divider()
# ------------------------------------------------------------------ STEP 2 + 3
a, b = st.columns(2)
with a:
    st.markdown('<span class="step">STEP 2</span> &nbsp;**Weekly product pulse** (internal)', unsafe_allow_html=True)
    st.caption(f"{r['pulse']['word_count']} words (limit {cfg['outputs']['pulse_max_words']})")
    with st.container(border=True):
        st.markdown(r["pulse"]["markdown"])
    st.download_button("⬇ weekly_pulse.md", r["pulse"]["markdown"], "weekly_pulse.md")
with b:
    st.markdown('<span class="step">STEP 3</span> &nbsp;**Fee explainer** (customer-facing snippet)', unsafe_allow_html=True)
    if r["explainer"]:
        st.caption(f"{len(r['explainer']['bullets'])} bullets · {len(r['explainer']['sources'])} official links · facts from verified knowledge file")
        with st.container(border=True):
            st.markdown(r["explainer"]["markdown"])
        st.download_button("⬇ fee_explainer.md", r["explainer"]["markdown"], "fee_explainer.md")
    else:
        st.info("No fee explainer (no fee confusion detected).")

st.divider()
# ------------------------------------------------------------------ STEP 4 — APPROVAL GATE
st.markdown('<span class="step">STEP 4</span> &nbsp;**Approval gate → MCP actions (n8n → Google Docs + Gmail draft)**', unsafe_allow_html=True)
status = {"pending": '<span class="pill-wait">⏳ Pending human approval — nothing has been sent</span>',
          "approved": '<span class="pill-ok">✅ Approved — MCP actions executed</span>',
          "rejected": '<span class="pill-no">⛔ Rejected — nothing was sent</span>'}[ss.approval]
st.markdown(status, unsafe_allow_html=True)

with st.expander("👀 Preview exactly what will be sent (tool calls)", expanded=ss.approval == "pending"):
    for call in mcp_actions.preview_calls(r["doc_text"], r["email"]["subject"], r["email"]["body"]):
        st.markdown(f"**Tool {call['step']}: `{call['tool']}`**")
        args = call["arguments"]
        if "text" in args:
            st.code(args["text"], language="text")
        else:
            st.markdown(f"**To:** {args['to']}  \n**Subject:** {args['subject']}")
            st.code(args["body"], language="text")
    st.markdown("**Doc entry fields (as required):**")
    st.json(r["doc_entry"], expanded=False)

if ss.approval == "pending":
    with st.form("approval_form"):
        approver = st.text_input("Approver name", placeholder="e.g. Jash (PM)")
        needs_code = bool(secret("APPROVER_PASSCODE"))
        code = st.text_input("Approver passcode", type="password") if needs_code else ""
        reviewed = st.checkbox("I have reviewed the pulse, the fee explainer and both tool calls above.")
        col_a, col_r = st.columns(2)
        approve = col_a.form_submit_button("✅ Approve & run MCP actions", type="primary", use_container_width=True)
        reject = col_r.form_submit_button("⛔ Reject", use_container_width=True)
    if reject:
        ss.approval = "rejected"
        st.rerun()
    if approve:
        if not reviewed:
            st.warning("Please tick the review checkbox first.")
        elif needs_code and code != secret("APPROVER_PASSCODE"):
            st.error("Wrong passcode — actions not run.")
        else:
            with st.spinner("Calling n8n MCP tools: append_to_doc → create_email_draft …"):
                ss.mcp_result = mcp_actions.execute(r["doc_entry"], r["doc_text"], r["email"]["subject"], r["email"]["body"], approver)
            ss.approval = "approved" if ss.mcp_result["status"] in ("done", "partial") else "pending"
            st.rerun()

res = ss.mcp_result
if res:
    if res["status"] == "failed":
        st.error(f"MCP actions failed (nothing was approved as done): {res['error']}")
    else:
        st.success(f"MCP actions {res['status']} via {res['transport']} transport.")
        for c in res["calls"]:
            st.markdown(f"- {'✅' if c['ok'] else '⚠️'} **{c['tool']}** — {c['result'][:300]}")
        links = []
        if secret("GOOGLE_DOC_URL"):
            links.append(f"[📄 Open the notes doc]({secret('GOOGLE_DOC_URL')})")
        links.append("[✉️ Open Gmail drafts](https://mail.google.com/mail/u/0/#drafts)")
        st.markdown(" · ".join(links))
    st.caption(f"Audit: {res.get('audit')}")
if ss.approval == "rejected":
    st.caption("Click Run analysis again to create a new version for approval.")

st.divider()
st.download_button("⬇ doc_entry.json", json.dumps(r["doc_entry"], indent=2, ensure_ascii=False), "doc_entry.json")
st.caption("Built for Milestone 5 · Data: public Google Play reviews · Facts in the explainer come only from official Groww / SEBI pages listed.")
