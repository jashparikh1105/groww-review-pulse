"""Steps 2 & 3 — Weekly Product Pulse (≤250 words) and Fee Explainer (≤6 bullets, 2 official links).

Controlled generation: the LLM writes only short pieces (theme one-liners, observation, 3 actions,
fact selection). The final layout, word limit, bullet limit and links are enforced in code.
"""
from __future__ import annotations

import json
import re
from datetime import datetime

from src import llm
from src.config import get_config, get_fee_kb

PULSE_SYSTEM = """You write a weekly internal product pulse for the Groww product team from app-review insights.
Return JSON:
{"theme_lines":["<max 14 words per top theme: WHAT users say about it (the concrete issue or praise). Do NOT repeat the theme name, share, rating or review count — those are shown already>", ...],
 "key_observation":"<max 45 words: what is going wrong or trending, cite numbers given>",
 "actions":["<max 16 words, concrete product action>","...","..."]}
Rules: exactly one theme line per top theme in the same order, exactly 3 actions, use only the numbers provided,
neutral and specific, no marketing language, no investment advice."""

FEE_SYSTEM = """You prepare a customer-support explanation of a fee.
You get the user confusion found in reviews and a numbered list of VERIFIED facts.
Choose the facts that best clear up this confusion, most important first (at most 6).
Return JSON: {"fact_ids":[<numbers>],"title":"<max 10 words, neutral>"}
Only choose from the list. Do not write new facts."""


def word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9₹%][\w₹%.,'’/-]*", re.sub(r"[#>*_`]", " ", text)))


def _week_label(stats: dict) -> str:
    return datetime.now().strftime("%d %b %Y")


# ------------------------------------------------------------------ pulse
def _pulse_pieces(stats: dict, insights: dict) -> dict:
    top = insights["top_themes"]
    fee = insights.get("fee_issue")
    if llm.available():
        brief = {
            "reviews": stats["reviews"], "period": f"{stats['date_from']} – {stats['date_to']}",
            "avg_rating": stats["avg_rating"],
            "top_themes": [{k: t[k] for k in ("name", "description", "share_pct", "avg_rating", "count")} | {"trend": t["trend"]}
                           for t in top],
            "fee_issue": {k: fee[k] for k in ("label", "matching_reviews", "with_confusion_words", "confusion_summary")} if fee else None,
        }
        try:
            out = llm.chat_json(PULSE_SYSTEM, json.dumps(brief, ensure_ascii=False), temperature=0.2)
            if len(out.get("theme_lines", [])) == len(top) and len(out.get("actions", [])) >= 3:
                out["actions"] = out["actions"][:3]
                # guard: a line that just repeats the theme name / numbers is replaced by the theme description
                out["theme_lines"] = [
                    t["description"] if (t["name"].lower() in line.lower() or re.search(r"\d+(\.\d+)?%|\bavg\b|reviews\b", line))
                    else line
                    for t, line in zip(top, out["theme_lines"])]
                return out
        except (llm.LLMError, ValueError, KeyError, TypeError) as e:
            print(f"[pulse] LLM failed, using template: {e}")
    # deterministic fallback
    rising = max(top, key=lambda t: t["trend"]["delta_pts"])
    obs = (f"'{rising['name']}' is {rising['trend']['direction']} ({rising['trend']['recent_share_pct']}% of reviews in the last "
           f"2 weeks vs {rising['trend']['earlier_share_pct']}% before).")
    if fee:
        obs += f" {fee['matching_reviews']} reviews show confusion about {fee['label']}."
    return {
        "theme_lines": [t["description"][:110] for t in top],
        "key_observation": obs,
        "actions": [
            f"Investigate root causes behind '{top[0]['name']}' and publish a fix timeline.",
            f"Show a clear charges breakdown before order confirmation for {fee['label']}." if fee
            else "Add in-app explanations for the most common complaints.",
            "Add an in-app feedback tag for these themes to track weekly movement.",
        ],
    }


def build_pulse(stats: dict, insights: dict) -> dict:
    max_words = get_config()["outputs"]["pulse_max_words"]
    p = _pulse_pieces(stats, insights)
    top, quotes = insights["top_themes"], insights["quotes"]

    def render(quote_chars: int) -> str:
        lines = [f"## Groww Weekly Product Pulse — {_week_label(stats)}",
                 f"*Source: {stats['reviews']} Google Play reviews, {stats['date_from']} – {stats['date_to']} · avg {stats['avg_rating']}★*",
                 "", "**Top themes**"]
        for i, (t, line) in enumerate(zip(top, p["theme_lines"]), 1):
            lines.append(f"{i}. **{t['name']}** ({t['share_pct']}%, {t['avg_rating']}★, {t['trend']['direction']}) — {line}")
        lines += ["", "**What users say**"]
        for q in quotes:
            txt = q["text"] if len(q["text"]) <= quote_chars else q["text"][:quote_chars].rsplit(" ", 1)[0] + " …"
            lines.append(f"> \"{txt}\" — {q['rating']}★, {q['theme']}")
        lines += ["", f"**Key observation:** {p['key_observation']}", "", "**Action ideas**"]
        lines += [f"{i}. {a}" for i, a in enumerate(p["actions"], 1)]
        return "\n".join(lines)

    for qc in (220, 160, 120, 90, 60):
        md = render(qc)
        if word_count(md) <= max_words:
            break
    return {"markdown": md, "word_count": word_count(md), "pieces": p}


# ------------------------------------------------------------------ fee explainer
def build_fee_explainer(fee_issue: dict | None) -> dict | None:
    if not fee_issue:
        return None
    cfg = get_config()["outputs"]
    kb = get_fee_kb()
    fee = kb["fees"][fee_issue["fee_id"]]
    facts = fee["facts"]
    ids, title = list(range(len(facts))), fee["label"]
    if llm.available():
        listing = "\n".join(f"{i}. {f}" for i, f in enumerate(facts))
        try:
            out = llm.chat_json(FEE_SYSTEM, f"USER CONFUSION: {fee_issue['confusion_summary']}\n\nFACTS:\n{listing}", temperature=0)
            picked = [int(i) for i in out.get("fact_ids", []) if str(i).isdigit() and 0 <= int(i) < len(facts)]
            if picked:
                ids = list(dict.fromkeys(picked))
            title = (out.get("title") or title).strip()
        except (llm.LLMError, ValueError, KeyError, TypeError) as e:
            print(f"[explainer] LLM failed, using all facts in order: {e}")
    bullets = [facts[i] for i in ids][: cfg["explainer_max_bullets"]]
    sources = fee["sources"][: cfg["explainer_source_links"]]
    last_checked = datetime.strptime(kb["last_checked"], "%Y-%m-%d").strftime("%d %b %Y")
    md = "\n".join(
        [f"### {title}", ""] + [f"- {b}" for b in bullets] + ["", "**Official sources:**"] +
        [f"- [{s['title']}]({s['url']})" for s in sources] + ["", f"*Last checked: {last_checked}*"])
    return {"fee_id": fee_issue["fee_id"], "title": title, "bullets": bullets, "sources": sources,
            "last_checked": last_checked, "markdown": md}


# ------------------------------------------------------------------ MCP payloads
def doc_entry(stats: dict, insights: dict, pulse: dict, explainer: dict | None) -> dict:
    """Exactly the fields the brief asks to append to the Notes/Doc."""
    return {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "top_themes": [t["name"] for t in insights["top_themes"]],
        "weekly_pulse": pulse["markdown"],
        "identified_fee_issue": insights["fee_issue"]["label"] if insights.get("fee_issue") else None,
        "explanation_bullets": explainer["bullets"] if explainer else [],
        "source_links": [s["url"] for s in explainer["sources"]] if explainer else [],
    }


def _plain(md: str) -> str:
    md = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1: \2", md)
    md = re.sub(r"[*#`]", "", md)
    return md.replace("> ", "  ").strip()


def doc_text(entry: dict) -> str:
    """Human-readable block appended to the Google Doc (plus the raw JSON for traceability)."""
    sep = "=" * 60
    parts = [sep, f"WEEKLY PULSE ENTRY — {entry['date']}", sep,
             "Top themes: " + "; ".join(entry["top_themes"]), "",
             _plain(entry["weekly_pulse"]), "",
             f"Identified fee issue: {entry['identified_fee_issue']}",
             "Explanation:"] + [f"  • {b}" for b in entry["explanation_bullets"]] + \
            ["Sources:"] + [f"  - {u}" for u in entry["source_links"]] + \
            ["", "JSON: " + json.dumps(entry, ensure_ascii=False), "", ""]
    return "\n".join(parts)


def email_draft(entry: dict, explainer: dict | None) -> dict:
    fee_label = entry["identified_fee_issue"] or "No fee issue detected"
    subject = f"Weekly Product Pulse + Customer Clarification — {fee_label} ({entry['date']})"
    snippet = ""
    if explainer:
        snippet = "\n".join([f"{explainer['title']}"] + [f"• {b}" for b in explainer["bullets"]] +
                            ["", "Official sources:"] + [f"- {s['url']}" for s in explainer["sources"]] +
                            [f"Last checked: {explainer['last_checked']}"])
    body = "\n".join([
        "Hi team,", "",
        "Here is this week's product pulse from Groww Play Store reviews, followed by a reusable support snippet.", "",
        "— WEEKLY PRODUCT PULSE —", _plain(entry["weekly_pulse"]), "",
        "— SUPPORT SNIPPET (copy-paste for customers) —", snippet or "No fee confusion detected this week.", "",
        "This is a draft for review. Facts-only; no investment advice.",
    ])
    return {"subject": subject, "body": body}
