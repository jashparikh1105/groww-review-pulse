"""End-to-end MCP test: start the local MCP server, then run the real client used by the Approve button."""
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from src import mcp_actions

ROOT = Path(__file__).resolve().parent.parent


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture()
def local_server(tmp_path):
    port = _free_port()
    proc = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "local_mcp_server.py"), str(port), str(tmp_path)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.2)
    yield f"http://127.0.0.1:{port}/mcp", tmp_path
    proc.terminate()


def test_no_server_configured_fails_safely():
    res = mcp_actions.execute({}, "t", "s", "b", "tester")
    assert res["status"] == "failed" and "MCP_SERVER_URL" in res["error"]


def test_approved_actions_call_both_tools(local_server, monkeypatch):
    url, out = local_server
    monkeypatch.setenv("MCP_SERVER_URL", url)
    res = mcp_actions.execute({"date": "2026-12-01"}, "ENTRY TEXT 123", "Weekly Product Pulse + Customer Clarification — X",
                              "BODY", "tester")
    assert res["status"] == "done", res
    assert [c["tool"] for c in res["calls"]] == ["append_to_doc", "create_email_draft"]
    assert "ENTRY TEXT 123" in (out / "notes_doc.md").read_text()
    drafts = list((out / "email_drafts").glob("*.eml"))
    assert len(drafts) == 1 and "Weekly Product Pulse" in drafts[0].read_text()


def test_arg_mapping_for_n8n_style_names():
    class T:  # mimics n8n $fromAI parameter names
        def __init__(self, name, props):
            self.name, self.inputSchema = name, {"properties": {p: {"type": "string"} for p in props}}
    d, e = mcp_actions.build_args(T("append_to_doc", ["entry_text"]), T("create_email_draft", ["email_subject", "email_body", "send_to"]),
                                  "DOC", "SUBJ", "BODY", "me@x.com")
    assert d == {"entry_text": "DOC"}
    assert e == {"email_subject": "SUBJ", "email_body": "BODY", "send_to": "me@x.com"}
