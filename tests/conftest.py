import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["GROQ_API_KEY"] = ""          # offline: template mode unless a test mocks the LLM
os.environ["MCP_SERVER_URL"] = ""
os.environ["N8N_WEBHOOK_URL"] = ""

from src.config import get_config  # noqa: E402

get_config()["embedding"]["backend"] = "tfidf"   # no model download in tests


@pytest.fixture(scope="session")
def fixture_csv(tmp_path_factory):
    from tests.make_fixture import make
    p = tmp_path_factory.mktemp("data") / "reviews.csv"
    make().to_csv(p, index=False)
    return str(p)
