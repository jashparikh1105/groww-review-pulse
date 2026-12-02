"""Loads config.yaml, fee_knowledge.yaml and secrets (.env locally, st.secrets on Streamlit Cloud)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


@lru_cache(maxsize=1)
def get_config() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "config" / "config.yaml").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def get_fee_kb() -> dict[str, Any]:
    return yaml.safe_load((ROOT / "config" / "fee_knowledge.yaml").read_text(encoding="utf-8"))


def secret(name: str, default: str = "") -> str:
    """Environment variable first, then Streamlit secrets (if running inside Streamlit)."""
    val = os.getenv(name)
    if val:
        return val.strip()
    try:
        import streamlit as st  # noqa: WPS433

        if name in st.secrets:
            return str(st.secrets[name]).strip()
    except Exception:  # noqa: BLE001 - not in Streamlit / no secrets file
        pass
    return default


def path(rel: str) -> Path:
    return ROOT / rel
