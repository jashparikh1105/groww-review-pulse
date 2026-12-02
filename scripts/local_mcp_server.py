"""A tiny LOCAL MCP server with the same two tools as the n8n workflow — for testing without n8n.

    python scripts/local_mcp_server.py          (listens on http://127.0.0.1:8765/mcp)
    then set MCP_SERVER_URL=http://127.0.0.1:8765/mcp in .env and run the app locally.

Writes to outputs/notes_doc.md and outputs/email_drafts/*.eml instead of Google Docs / Gmail.
"""
from __future__ import annotations

import sys
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mcp.server.fastmcp import FastMCP  # noqa: E402

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "outputs"
mcp = FastMCP("groww-pulse-local", host="127.0.0.1", port=PORT)


@mcp.tool()
def append_to_doc(text: str) -> str:
    """Append the weekly pulse entry to the end of the notes document."""
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "notes_doc.md").open("a", encoding="utf-8") as f:
        f.write(text + "\n")
    return f"Appended {len(text)} characters to notes_doc.md"


@mcp.tool()
def create_email_draft(subject: str, body: str, to: str = "") -> str:
    """Create an email draft (saved as .eml, never sent)."""
    d = OUT / "email_drafts"
    d.mkdir(parents=True, exist_ok=True)
    msg = EmailMessage()
    msg["Subject"], msg["To"], msg["X-Unsent"] = subject, to, "1"
    msg.set_content(body)
    f = d / f"draft_{datetime.now():%Y%m%d_%H%M%S}.eml"
    f.write_bytes(bytes(msg))
    return f"Draft saved: {f.name}"


if __name__ == "__main__":
    print(f"Local MCP server on http://127.0.0.1:{PORT}/mcp")
    mcp.run(transport="streamable-http")
