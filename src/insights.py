"""Step 1 — Review Intelligence Layer.

themes (≤5)  ->  top 3 themes  ->  3 real quotes  ->  1 recurring fee confusion
"""
from __future__ import annotations

import re
from collections import Counter

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

from src import llm
from src.clustering import cluster, representatives
from src.config import get_config, get_fee_kb

THEME_SYSTEM = """You label clusters of app-store reviews for a product team.
For each cluster you get its size and representative reviews (id, star rating, text).
Return JSON: {"themes":[{"cluster":<int>,"name":"<2-4 word theme name>","description":"<one factual sentence about what users say>","sentiment":"negative|mixed|positive"}]}
Rules: one entry per cluster, names must be distinct, describe only what the reviews say, no speculation.
Name the TOPIC (a feature, process or problem, e.g. "Withdrawal Delays", "Easy UI & Onboarding", "Charges & Brokerage"),
never a sentiment ("Positive Feedback", "Good Experience", "Highly Positive" are NOT allowed).
If two clusters look similar, name each by what makes it different."""

QUOTE_SYSTEM = """You pick user quotes for an internal product note.
For each theme choose the ONE review id whose text best represents the theme: clear, specific, readable, no personal data.
Return JSON: {"quotes":[{"theme":"<theme name>","rid":"<review id>"}]}  — exactly one per theme, ids must come from the list."""

FEE_SYSTEM = """You analyse app reviews that mention fees or charges.
You get candidate fee types (with how many reviews matched each) and sample reviews.
Pick the ONE fee/charge users are most frequently confused or surprised about.
Return JSON: {"fee_id":"<one of the candidate ids>","confusion_summary":"<1-2 sentences, factual, describing what users think is happening>","evidence_rids":["<ids of 2-4 reviews that show it>"]}
Use only the reviews given. Do not invent numbers."""


# ------------------------------------------------------------------ themes
def _keywords(texts: list[str], n: int = 4) -> list[str]:
    try:
        from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
        stop = list(ENGLISH_STOP_WORDS | {"app", "groww", "good", "use", "using", "nice", "best", "fixture", "really", "just", "like"})
        tf = TfidfVectorizer(stop_words=stop, ngram_range=(1, 2), min_df=1, max_features=2000)
        x = tf.fit_transform(texts)
        scores = x.sum(axis=0).A1
        terms = tf.get_feature_names_out()
        return [terms[i] for i in scores.argsort()[::-1][:n]]
    except ValueError:
        return []


def _trend(df: pd.DataFrame, mask: pd.Series) -> dict:
    """Share of reviews in this theme in the last 2 weeks vs the weeks before."""
    weeks = sorted(df["week"].unique())
    recent = weeks[-2:]
    r = df[df["week"].isin(recent)]
    e = df[~df["week"].isin(recent)]
    rs = float(mask[r.index].mean() * 100) if len(r) else 0.0
    es = float(mask[e.index].mean() * 100) if len(e) else 0.0
    delta = round(rs - es, 1)
    return {"recent_share_pct": round(rs, 1), "earlier_share_pct": round(es, 1), "delta_pts": delta,
            "direction": "rising" if delta >= 2 else "falling" if delta <= -2 else "steady"}


def build_themes(df: pd.DataFrame) -> tuple[list[dict], pd.DataFrame, dict]:
    cfg = get_config()["themes"]
    work, info = cluster(df)
    clusters = sorted(work["cluster"].unique())
    payload, rep_map = [], {}
    for c in clusters:
        reps = representatives(work, c, cfg["samples_per_theme_for_llm"])
        rep_map[c] = reps
        lines = "\n".join(f"- {r.rid} ({r.rating}★): {r.text[:220]}" for r in reps.itertuples())
        payload.append(f"CLUSTER {c} — {int((work['cluster'] == c).sum())} reviews\n{lines}")

    names = {}
    if llm.available():
        try:
            out = llm.chat_json(THEME_SYSTEM, "\n\n".join(payload))
            for t in out.get("themes", []):
                names[int(t["cluster"])] = t
        except (llm.LLMError, ValueError, KeyError, TypeError) as e:
            print(f"[themes] LLM naming failed, using keywords: {e}")

    themes = []
    full_mask_base = pd.Series(False, index=df.index)
    for c in clusters:
        members = work[work["cluster"] == c]
        kw = _keywords(members["text"].tolist())
        t = names.get(c, {})
        name = (t.get("name") or " / ".join(kw[:2]).title() or f"Theme {c + 1}").strip()
        mask = full_mask_base.copy()
        mask[members.index] = True
        themes.append({
            "cluster": int(c),
            "name": name,
            "description": t.get("description") or f"Reviews mentioning {', '.join(kw)}.",
            "sentiment": t.get("sentiment") or ("negative" if members["rating"].mean() < 3 else "positive"),
            "count": int(len(members)),
            "share_pct": round(len(members) / len(work) * 100, 1),
            "avg_rating": round(float(members["rating"].mean()), 2),
            "keywords": kw,
            "trend": _trend(df, mask),
        })
    # make names unique
    seen = Counter()
    for t in themes:
        seen[t["name"]] += 1
        if seen[t["name"]] > 1:
            t["name"] = f"{t['name']} ({seen[t['name']]})"
    themes.sort(key=lambda t: t["count"], reverse=True)
    for i, t in enumerate(themes, 1):
        t["rank"] = i
    work["theme"] = work["cluster"].map({t["cluster"]: t["name"] for t in themes})
    return themes, work, info


# ------------------------------------------------------------------ quotes
def _clip(text: str, max_chars: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return (cut[: end + 1] if end > max_chars * 0.5 else cut.rsplit(" ", 1)[0]) + " …"


def pick_quotes(work: pd.DataFrame, top: list[dict]) -> list[dict]:
    cfg = get_config()["themes"]
    cands = {}
    for t in top:
        g = work[(work["cluster"] == t["cluster"]) & work["text"].str.len().between(cfg["quote_min_chars"], 600)]
        g = g.sort_values("dist").head(8)
        if g.empty:
            g = work[work["cluster"] == t["cluster"]].sort_values("dist").head(3)
        cands[t["name"]] = g

    chosen = {}
    if llm.available():
        listing = "\n\n".join(
            f"THEME: {name}\n" + "\n".join(f"- {r.rid} ({r.rating}★): {r.text[:300]}" for r in g.itertuples())
            for name, g in cands.items())
        try:
            out = llm.chat_json(QUOTE_SYSTEM, listing, temperature=0)
            for q in out.get("quotes", []):
                if q.get("theme") in cands and q.get("rid") in set(cands[q["theme"]]["rid"]):
                    chosen[q["theme"]] = q["rid"]
        except (llm.LLMError, ValueError, KeyError, TypeError) as e:
            print(f"[quotes] LLM pick failed, using nearest-to-centre: {e}")

    quotes = []
    for name, g in cands.items():
        rid = chosen.get(name, g.iloc[0]["rid"])
        row = work[work["rid"] == rid].iloc[0]
        quotes.append({"theme": name, "rid": rid, "rating": int(row["rating"]), "date": row["date"].strftime("%d %b %Y"),
                       "text": _clip(row["text"], cfg["quote_max_chars"]), "verbatim": True})
    return quotes[: cfg["quotes"]]


# ------------------------------------------------------------------ fee confusion
def _has_any(text: str, words: list[str]) -> bool:
    return any(w in text for w in words)


def detect_fee_issue(df: pd.DataFrame) -> dict | None:
    kb = get_fee_kb()
    fees = kb["fees"]
    low = df["text"].str.lower()
    charge_mask = low.map(lambda t: _has_any(t, kb["generic_charge_words"]))
    confusion_mask = low.map(lambda t: _has_any(t, kb["confusion_cues"]))

    stats = {}
    for fid, f in fees.items():
        explicit = low.map(lambda t, kws=f["keywords"]: _has_any(t, kws))
        implicit = pd.Series(False, index=df.index)
        if f.get("implicit_cues"):
            implicit = charge_mask & confusion_mask & low.map(lambda t, c=f["implicit_cues"]: _has_any(t, c)) & ~explicit
        matched = explicit | implicit
        stats[fid] = {
            "explicit": int(explicit.sum()), "implicit": int(implicit.sum()),
            "with_confusion": int((matched & confusion_mask).sum()),
            "score": float(explicit.sum() + 0.5 * implicit.sum() + 0.5 * (matched & confusion_mask).sum()),
            "mask": matched,
        }
    ranked = sorted(stats.items(), key=lambda kv: kv[1]["score"], reverse=True)
    if not ranked or ranked[0][1]["score"] == 0:
        return None

    cand_ids = [fid for fid, s in ranked[:3] if s["score"] > 0]
    fee_id, summary, evidence = cand_ids[0], "", []
    if llm.available():
        blocks = []
        for fid in cand_ids:
            sample = df[stats[fid]["mask"]].sort_values("thumbs_up" if "thumbs_up" in df else "date", ascending=False).head(10)
            blocks.append(f"CANDIDATE {fid} — {fees[fid]['label']} — {int(stats[fid]['mask'].sum())} matching reviews\n" +
                          "\n".join(f"- {r.rid} ({r.rating}★): {r.text[:300]}" for r in sample.itertuples()))
        try:
            out = llm.chat_json(FEE_SYSTEM, "\n\n".join(blocks), temperature=0)
            if out.get("fee_id") in cand_ids:
                fee_id = out["fee_id"]
            summary = (out.get("confusion_summary") or "").strip()
            evidence = [r for r in out.get("evidence_rids", []) if r in set(df["rid"])]
        except (llm.LLMError, ValueError, KeyError, TypeError) as e:
            print(f"[fee] LLM step failed, using keyword ranking: {e}")

    s = stats[fee_id]
    matches = df[s["mask"]]
    if not evidence:
        evidence = matches.sort_values("date", ascending=False)["rid"].head(3).tolist()
    if not summary:
        summary = (f"{int(s['mask'].sum())} reviews mention {fees[fee_id]['label']}, "
                   f"{s['with_confusion']} of them with words like 'hidden', 'extra', 'deducted' or 'why'.")
    ev_rows = df[df["rid"].isin(evidence)]
    return {
        "fee_id": fee_id,
        "label": fees[fee_id]["label"],
        "matching_reviews": int(s["mask"].sum()),
        "with_confusion_words": s["with_confusion"],
        "share_of_all_reviews_pct": round(float(s["mask"].mean() * 100), 1),
        "avg_rating_of_matches": round(float(matches["rating"].mean()), 2) if len(matches) else None,
        "confusion_summary": summary,
        "evidence": [{"rid": r.rid, "rating": int(r.rating), "text": _clip(r.text, 220)} for r in ev_rows.itertuples()],
        "candidates": [{"fee_id": fid, "label": fees[fid]["label"], "matches": int(stats[fid]["mask"].sum()),
                        "score": round(stats[fid]["score"], 1)} for fid, _ in ranked[:5]],
    }


def analyse(df: pd.DataFrame) -> dict:
    themes, work, info = build_themes(df)
    top = themes[: get_config()["themes"]["top_n"]]
    return {
        "clustering": info,
        "themes": themes,
        "top_themes": top,
        "quotes": pick_quotes(work, top),
        "fee_issue": detect_fee_issue(df),
    }
