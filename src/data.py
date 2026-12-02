"""Load, clean and filter the reviews CSV."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

import pandas as pd

from src.config import get_config, path

PII = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    (re.compile(r"(?:\+?91[\s-]?)?(?<!\d)[6-9]\d{9}(?!\d)"), "[phone]"),
    (re.compile(r"\b[A-Za-z]{5}[0-9]{4}[A-Za-z]\b"), "[PAN]"),
    (re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)"), "[ID]"),
    (re.compile(r"(?<!\d)\d{11,18}(?!\d)"), "[number]"),
]


def scrub_pii(text: str) -> str:
    """Mask emails, phone numbers, PAN, Aadhaar-like and long account numbers inside review text."""
    text = str(text or "")
    for pattern, repl in PII:
        text = pattern.sub(repl, text)
    return text


def load_reviews(csv_path: str | None = None, weeks: int | None = None, file=None) -> pd.DataFrame:
    """Read the CSV (path or uploaded file), clean it, keep the last `weeks` weeks."""
    cfg = get_config()["reviews"]
    df = pd.read_csv(file if file is not None else path(csv_path or cfg["csv_path"]))
    required = {"date", "rating", "text"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"CSV is missing columns: {sorted(missing)} (needs date, rating, text)")
    if "review_id" not in df.columns:
        df["review_id"] = [f"r{i}" for i in range(len(df))]
    df["date"] = pd.to_datetime(df["date"], errors="coerce", utc=True).dt.tz_localize(None)
    df = df.dropna(subset=["date"])
    df["text"] = df["text"].fillna("").astype(str).map(scrub_pii).str.strip()
    df["rating"] = pd.to_numeric(df["rating"], errors="coerce").fillna(0).astype(int)
    df = df[df["text"] != ""].drop_duplicates(subset=["text"])
    weeks = weeks or cfg["weeks"]
    end = df["date"].max()
    df = df[df["date"] >= end - timedelta(weeks=weeks)].copy()
    df["week"] = df["date"].dt.to_period("W-SUN").dt.start_time.dt.date.astype(str)
    df["words"] = df["text"].str.split().str.len()
    df = df.sort_values("date", ascending=False).reset_index(drop=True)
    df["rid"] = [f"R{i + 1}" for i in range(len(df))]   # short stable ids for the LLM
    return df


def summary_stats(df: pd.DataFrame) -> dict:
    return {
        "reviews": int(len(df)),
        "date_from": df["date"].min().strftime("%d %b %Y"),
        "date_to": df["date"].max().strftime("%d %b %Y"),
        "weeks": int(df["week"].nunique()),
        "avg_rating": round(float(df["rating"].mean()), 2),
        "rating_counts": {int(k): int(v) for k, v in df["rating"].value_counts().sort_index().items()},
        "analysed_on": datetime.now().strftime("%d %b %Y"),
    }
