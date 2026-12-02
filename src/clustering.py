"""Step 1a — Group reviews into at most 5 themes.

1. Turn each review into a vector (MiniLM sentence embeddings; TF-IDF fallback).
2. KMeans for k = 3..5, keep the k with the best silhouette score (never more than 5).
3. For each cluster keep the reviews closest to the centre as "representative" examples.
The LLM later only NAMES the clusters — the grouping itself is done by maths, so it is repeatable.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import normalize

from src.config import get_config, path


def embed(texts: list[str]) -> tuple[np.ndarray, str]:
    cfg = get_config()["embedding"]
    if cfg["backend"] in ("auto", "minilm"):
        try:
            from fastembed import TextEmbedding

            model = TextEmbedding(cfg["minilm_model"], cache_dir=str(path(".model_cache")))
            vecs = np.array(list(model.embed(texts)))
            return normalize(vecs), "MiniLM (all-MiniLM-L6-v2)"
        except Exception as e:  # noqa: BLE001 - no internet / package missing -> fallback
            if cfg["backend"] == "minilm":
                raise
            print(f"[embed] MiniLM unavailable ({type(e).__name__}); using TF-IDF")
    tfidf = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), min_df=2, max_features=5000, sublinear_tf=True)
    x = tfidf.fit_transform(texts)
    n_comp = max(2, min(100, x.shape[1] - 1, len(texts) - 1))
    vecs = TruncatedSVD(n_components=n_comp, random_state=cfg["random_state"]).fit_transform(x)
    return normalize(vecs), "TF-IDF + LSA"


def cluster(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Adds `cluster` and `dist` columns to the reviews used for themes. Returns (df, info)."""
    cfg = get_config()
    max_k = cfg["themes"]["max_themes"]
    rs = cfg["embedding"]["random_state"]
    work = df[df["words"] >= cfg["reviews"]["min_words_for_themes"]].copy()
    if len(work) < 20:
        raise ValueError(f"Only {len(work)} usable reviews — need at least 20 to find themes.")
    vecs, method = embed(work["text"].tolist())

    best = None
    for k in range(3, max_k + 1):
        km = KMeans(n_clusters=k, n_init=10, random_state=rs).fit(vecs)
        score = silhouette_score(vecs, km.labels_, sample_size=min(2000, len(vecs)), random_state=rs)
        if best is None or score > best[0] + 0.005:   # prefer fewer clusters unless clearly better
            best = (score, k, km)
    score, k, km = best
    work["cluster"] = km.labels_
    work["dist"] = np.linalg.norm(vecs - km.cluster_centers_[km.labels_], axis=1)
    info = {"method": method, "k": int(k), "silhouette": round(float(score), 3), "clustered_reviews": int(len(work))}
    return work, info


def representatives(work: pd.DataFrame, cluster_id: int, n: int) -> pd.DataFrame:
    """Reviews nearest the cluster centre, longer ones first among near-ties."""
    g = work[work["cluster"] == cluster_id].sort_values("dist")
    return g.head(n)
