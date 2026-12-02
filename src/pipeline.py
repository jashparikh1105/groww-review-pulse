"""Runs Steps 1–3 end to end and (optionally) saves every output to outputs/."""
from __future__ import annotations

import json
from datetime import datetime

from src import generate, insights, llm
from src.config import path
from src.data import load_reviews, summary_stats


def run(csv_path: str | None = None, file=None, save: bool = True) -> dict:
    df = load_reviews(csv_path, file=file)
    stats = summary_stats(df)
    ins = insights.analyse(df)
    pulse = generate.build_pulse(stats, ins)
    explainer = generate.build_fee_explainer(ins["fee_issue"])
    entry = generate.doc_entry(stats, ins, pulse, explainer)
    email = generate.email_draft(entry, explainer)
    result = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "llm": {"used": llm.available(), "models": llm.models()},
        "stats": stats, "insights": ins, "pulse": pulse, "explainer": explainer,
        "doc_entry": entry, "doc_text": generate.doc_text(entry), "email": email,
        "weekly_counts": df.groupby("week").size().to_dict(),
    }
    if save:
        save_outputs(result)
    return result


def save_outputs(r: dict) -> None:
    out = path("outputs")
    out.mkdir(exist_ok=True)
    (out / "weekly_pulse.md").write_text(r["pulse"]["markdown"] + "\n", encoding="utf-8")
    if r["explainer"]:
        (out / "fee_explainer.md").write_text(r["explainer"]["markdown"] + "\n", encoding="utf-8")
    (out / "doc_entry.json").write_text(json.dumps(r["doc_entry"], indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "email_draft.txt").write_text(f"Subject: {r['email']['subject']}\n\n{r['email']['body']}\n", encoding="utf-8")
    slim = {k: v for k, v in r.items() if k not in ("doc_text",)}
    (out / "analysis.json").write_text(json.dumps(slim, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    update_readme(r)


def _replace_block(text: str, name: str, body: str) -> str:
    start, end = f"<!-- {name}_START -->", f"<!-- {name}_END -->"
    if start not in text or end not in text:
        return text
    return text.split(start)[0] + start + "\n" + body.strip() + "\n" + end + text.split(end, 1)[1]


def update_readme(r: dict) -> None:
    readme = path("README.md")
    if not readme.exists():
        return
    fee = r["insights"]["fee_issue"]
    if fee:
        ev = "\n".join(f"> “{e['text']}” — {e['rating']}★" for e in fee["evidence"][:3])
        fee_md = (f"**{fee['label']}** — found in **{fee['matching_reviews']} reviews** "
                  f"({fee['share_of_all_reviews_pct']}% of {r['stats']['reviews']}), {fee['with_confusion_words']} of them with "
                  f"confusion words (hidden / extra / deducted / why …).\n\n{fee['confusion_summary']}\n\n{ev}\n\n"
                  f"Explainer: [`outputs/fee_explainer.md`](outputs/fee_explainer.md)")
    else:
        fee_md = "No fee confusion detected in the latest run."
    text = readme.read_text(encoding="utf-8")
    text = _replace_block(text, "FEE_ISSUE", fee_md)
    text = _replace_block(text, "PULSE", r["pulse"]["markdown"] + f"\n\n*({r['pulse']['word_count']} words)*")
    readme.write_text(text, encoding="utf-8")
