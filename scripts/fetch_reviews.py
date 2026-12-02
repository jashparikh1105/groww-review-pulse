"""Step 0 — Download recent public Groww reviews from Google Play into a CSV.

Run on your laptop:   python scripts/fetch_reviews.py
Output:               data/groww_reviews.csv   (balanced sample, last N weeks, no user names)
                      data/fetch_report.json    (how many were downloaded per week)
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import get_config, path  # noqa: E402
from src.data import scrub_pii  # noqa: E402


def fetch(weeks: int | None = None) -> pd.DataFrame:
    from google_play_scraper import Sort, reviews

    cfg = get_config()
    rc = cfg["reviews"]
    weeks = weeks or rc["weeks"]
    cutoff = datetime.now(timezone.utc) - timedelta(weeks=weeks)
    print(f"Downloading Groww Play Store reviews since {cutoff:%d %b %Y} ...")

    rows, token = [], None
    while len(rows) < rc["max_fetch"]:
        batch, token = reviews(
            cfg["product"]["play_store_app_id"], lang=rc["lang"], country=rc["country"],
            sort=Sort.NEWEST, count=200, continuation_token=token,
        )
        if not batch:
            break
        rows.extend(batch)
        oldest = batch[-1]["at"].replace(tzinfo=timezone.utc)
        print(f"  {len(rows):>6} reviews, oldest so far {oldest:%d %b %Y}")
        if oldest < cutoff or token is None:
            break

    df = pd.DataFrame(rows)
    if df.empty:
        raise SystemExit("No reviews downloaded — check your internet connection and try again.")
    df["at"] = pd.to_datetime(df["at"], utc=True)
    df = df[df["at"] >= cutoff].copy()
    # keep only what we need — NO user names / profile images (privacy)
    df = df.rename(columns={"reviewId": "review_id", "content": "text", "score": "rating",
                            "thumbsUpCount": "thumbs_up", "reviewCreatedVersion": "app_version", "at": "date"})
    df = df[["review_id", "date", "rating", "text", "thumbs_up", "app_version"]]
    df["text"] = df["text"].fillna("").map(scrub_pii)
    df = df[df["text"].str.strip() != ""]
    df["week"] = df["date"].dt.to_period("W-SUN").dt.start_time.dt.date.astype(str)
    return df


def balanced_sample(df: pd.DataFrame, per_week: int, seed: int = 42) -> pd.DataFrame:
    """Same number of reviews from every week, so one busy week doesn't dominate."""
    parts = [g.sample(min(len(g), per_week), random_state=seed) for _, g in df.groupby("week")]
    return pd.concat(parts).sort_values("date", ascending=False)


def main() -> None:
    cfg = get_config()
    full = fetch()
    sample = balanced_sample(full, cfg["reviews"]["per_week_sample"])
    out = path(cfg["reviews"]["csv_path"])
    out.parent.mkdir(parents=True, exist_ok=True)
    sample.assign(date=sample["date"].dt.strftime("%Y-%m-%d")).to_csv(out, index=False, encoding="utf-8")
    report = {
        "downloaded_at": datetime.now().isoformat(timespec="seconds"),
        "weeks": cfg["reviews"]["weeks"],
        "total_downloaded_in_window": int(len(full)),
        "sampled": int(len(sample)),
        "per_week_downloaded": full.groupby("week").size().to_dict(),
        "per_week_sampled": sample.groupby("week").size().to_dict(),
        "date_range": [str(full["date"].min().date()), str(full["date"].max().date())],
    }
    (out.parent / "fetch_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"\nSaved {len(sample)} reviews to {out}")


if __name__ == "__main__":
    main()
