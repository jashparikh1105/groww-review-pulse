"""FAKE reviews for offline tests only (clearly synthetic, never shipped as real data)."""
import random
from datetime import datetime, timedelta

import pandas as pd

TEMPLATES = {
    "crash": (["App keeps crashing when I open the portfolio page after the latest update",
               "The app freezes and crashes during market hours, very frustrating update",
               "Login fails again and again, app stuck on loading screen after update",
               "Since the new update the app crashes every time I try to place an order"], [1, 2]),
    "support": (["Customer support never replies to my ticket, waited for five days with no response",
                 "No proper customer care, chat support gives copy paste answers and closes ticket",
                 "Raised a complaint about withdrawal but support team is not responding at all"], [1, 2]),
    "dp": (["Why are there hidden charges when I sell shares? ₹20 deducted extra on every sell",
            "They deducted extra charges when I sold my stocks, not mentioned clearly, feels unfair",
            "DP charges on selling are too high, why charged twice when I sold the same stock",
            "Hidden charges on selling shares, I sold for small profit and charges ate it, why?"], [1, 2, 3]),
    "ui": (["Very easy to use app, clean interface and simple for beginners investing in mutual funds",
            "Great app for SIP and mutual funds, smooth experience and nice design",
            "Simple and user friendly interface, I like investing through this app daily"], [4, 5]),
    "ipo": (["IPO application process is smooth and allotment status updates quickly in the app",
             "Applied for IPO through UPI mandate easily, good experience overall with ipo section",
             "IPO section is helpful, mandate request comes fast and status is clear"], [4, 5]),
}
WEIGHTS = {"crash": 0.28, "support": 0.18, "dp": 0.16, "ui": 0.24, "ipo": 0.14}


def make(n: int = 360, seed: int = 7, end: datetime | None = None) -> pd.DataFrame:
    rnd = random.Random(seed)
    end = end or datetime(2026, 11, 30)
    rows = []
    keys, w = list(WEIGHTS), list(WEIGHTS.values())
    for i in range(n):
        k = rnd.choices(keys, w)[0]
        texts, ratings = TEMPLATES[k]
        txt = rnd.choice(texts)
        if rnd.random() < 0.5:
            txt += rnd.choice([" Please fix soon.", " Overall okay.", " Disappointed.", " Thanks team.", ""])
        if i == 0:
            txt += " Contact me at test.user@example.com or 9876543210"   # PII must be masked
        rows.append({"review_id": f"fx{i}", "date": (end - timedelta(days=rnd.randint(0, 83))).strftime("%Y-%m-%d"),
                     "rating": rnd.choice(ratings), "text": txt + f" (fixture {i})", "thumbs_up": rnd.randint(0, 40),
                     "app_version": "99.0.0"})
    rows += [{"review_id": f"short{i}", "date": end.strftime("%Y-%m-%d"), "rating": 5, "text": "good app",
              "thumbs_up": 0, "app_version": "99.0.0"} for i in range(5)]
    return pd.DataFrame(rows)
