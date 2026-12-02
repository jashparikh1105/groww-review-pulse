"""MCP actions — run ONLY after a human approves in the app.

The app is an MCP *client*. It connects to the n8n workflow that starts with an
"MCP Server Trigger" node and calls its two tools:
    append_to_doc       -> Google Docs: insert the entry at the end of the notes doc
    create_email_draft  -> Gmail: create a draft (never sends)

Settings (Streamlit secrets or .env):
    MCP_SERVER_URL     Production URL of the n8n MCP Server Trigger (streamable HTTP, or ending in /sse)
    MCP_BEARER_TOKEN   Bearer token configured on that node (optional but recommended)
    N8N_WEBHOOK_URL    Optional fallback: plain n8n webhook that does the same two steps
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any

import httpx

from src.config import path, secret

DOC_HINTS = ("append", "doc", "note")
EMAIL_HINTS = ("draft", "email", "gmail", "mail")


def configured() -> dict:
    return {"mcp": bool(secret("MCP_SERVER_URL")), "webhook": bool(secret("N8N_WEBHOOK_URL"))}


def _headers() -> dict:
    token = secret("MCP_BEARER_TOKEN")
    return {"Authorization": f"Bearer {token}"} if token else {}


def _find_tool(tools: list, hints: tuple[str, ...], exclude: str | None = None):
    for t in tools:
        name = t.name.lower()
        if exclude and t.name == exclude:
            continue
        if any(h in name for h in hints):
            return t
    return None


def _props(tool) -> dict:
    schema = getattr(tool, "inputSchema", None) or {}
    return schema.get("properties", {}) if isinstance(schema, dict) else {}


def _pick(props: dict, hints: tuple[str, ...]) -> str | None:
    for key in props:
        if any(h in key.lower() for h in hints):
            return key
    return None


def build_args(doc_tool, email_tool, doc_text: str, subject: str, body: str, to: str = "") -> tuple[dict, dict]:
    """Map our values onto whatever parameter names the n8n tools expose ($fromAI keys)."""
    dp = _props(doc_tool)
    doc_key = _pick(dp, ("text", "content", "entry", "body")) or (next(iter(dp)) if dp else "text")
    doc_args = {doc_key: doc_text}

    ep = _props(email_tool)
    email_args = {(_pick(ep, ("subject", "title")) or "subject"): subject,
                  (_pick(ep, ("body", "message", "content", "text")) or "body"): body}
    to_key = _pick(ep, ("to", "recipient", "send_to", "sendto", "email_address"))
    if to_key and to:
        email_args[to_key] = to
    return doc_args, email_args


def _result_text(res) -> str:
    parts = []
    for c in getattr(res, "content", []) or []:
        parts.append(getattr(c, "text", "") or str(c))
    return "\n".join(parts)[:1500]


async def _run_mcp(doc_text: str, subject: str, body: str, to: str) -> dict:
    from mcp import ClientSession
    from mcp.client.sse import sse_client
    from mcp.client.streamable_http import streamablehttp_client

    url = secret("MCP_SERVER_URL")
    transports = ["sse", "http"] if url.rstrip("/").endswith("/sse") else ["http", "sse"]
    last_err: Exception | None = None
    for transport in transports:
        try:
            if transport == "http":
                cm = streamablehttp_client(url, headers=_headers(), timeout=60)
            else:
                cm = sse_client(url if url.rstrip("/").endswith("/sse") else url.rstrip("/") + "/sse",
                                headers=_headers(), timeout=60)
            async with cm as streams:
                read, write = streams[0], streams[1]
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = (await session.list_tools()).tools
                    doc_tool = _find_tool(tools, DOC_HINTS)
                    email_tool = _find_tool(tools, EMAIL_HINTS, exclude=doc_tool.name if doc_tool else None)
                    if not doc_tool or not email_tool:
                        raise RuntimeError(f"MCP server tools found: {[t.name for t in tools]} — need a doc tool and an email-draft tool")
                    doc_args, email_args = build_args(doc_tool, email_tool, doc_text, subject, body, to)
                    r1 = await session.call_tool(doc_tool.name, doc_args)
                    r2 = await session.call_tool(email_tool.name, email_args)
                    return {
                        "transport": transport, "tools_listed": [t.name for t in tools],
                        "calls": [
                            {"tool": doc_tool.name, "args_keys": list(doc_args), "ok": not getattr(r1, "isError", False), "result": _result_text(r1)},
                            {"tool": email_tool.name, "args_keys": list(email_args), "ok": not getattr(r2, "isError", False), "result": _result_text(r2)},
                        ],
                    }
        except Exception as e:  # noqa: BLE001 - try the other transport
            last_err = e
    raise RuntimeError(f"MCP connection failed: {type(last_err).__name__}: {last_err}")


def _run_webhook(entry: dict, doc_text: str, subject: str, body: str, to: str) -> dict:
    r = httpx.post(secret("N8N_WEBHOOK_URL"), timeout=60, headers=_headers(),
                   json={"entry": entry, "doc_text": doc_text, "subject": subject, "body": body, "to": to})
    r.raise_for_status()
    return {"transport": "webhook", "calls": [{"tool": "n8n webhook (Docs + Gmail)", "ok": True, "result": r.text[:1500]}]}


def execute(entry: dict, doc_text: str, subject: str, body: str, approver: str) -> dict:
    """Called only from the Approve button. Returns a result dict and writes an audit line."""
    to = secret("DRAFT_TO_EMAIL")
    started = datetime.now().isoformat(timespec="seconds")
    try:
        if configured()["mcp"]:
            result = asyncio.run(_run_mcp(doc_text, subject, body, to))
        elif configured()["webhook"]:
            result = _run_webhook(entry, doc_text, subject, body, to)
        else:
            raise RuntimeError("No MCP_SERVER_URL (or N8N_WEBHOOK_URL) configured in secrets.")
        result["status"] = "done" if all(c["ok"] for c in result["calls"]) else "partial"
    except Exception as e:  # noqa: BLE001
        result = {"status": "failed", "error": str(e)}
    log = {"time": started, "approver": approver or "anonymous", "status": result["status"],
           "subject": subject, "transport": result.get("transport")}
    try:
        p = path("outputs/approval_log.jsonl")
        p.parent.mkdir(exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(log) + "\n")
    except OSError:
        pass
    result["audit"] = log
    return result


def preview_calls(doc_text: str, subject: str, body: str) -> list[dict[str, Any]]:
    """What will be sent, shown to the approver BEFORE anything happens."""
    return [
        {"step": 1, "tool": "append_to_doc (Google Docs via n8n MCP)", "arguments": {"text": doc_text}},
        {"step": 2, "tool": "create_email_draft (Gmail via n8n MCP — draft only, never sent)",
         "arguments": {"subject": subject, "body": body, "to": secret("DRAFT_TO_EMAIL") or "(left empty)"}},
    ]
