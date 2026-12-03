"""Zero-dependency stdio JSON-RPC 2.0 MCP server for claude-code-finops."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from .ledger import FinOpsLedger

TOOLS = [
    {
        "name": "finops_status",
        "description": "Return real-time USD spend, token counts, per-agent breakdown, and SHA-256 chain validity.",
        "inputSchema": {
            "type": "object",
            "properties": {"session_id": {"type": "string", "default": "default"}},
        },
    },
    {
        "name": "finops_replay",
        "description": "Run $0.00 offline counterfactual replay against a tighter USD cap or loop threshold.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string", "default": "default"},
                "simulated_cap_usd": {"type": "number", "default": 1.5},
                "simulated_max_repeats": {"type": "integer", "default": 3},
            },
        },
    },
]


def handle_rpc_request(req: dict[str, Any], ledger: FinOpsLedger) -> dict[str, Any] | None:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "claude-code-finops", "version": "1.0.0"},
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}
        sid = str(args.get("session_id", "default"))
        if name == "finops_status":
            data = ledger.session_summary(sid)
        elif name == "finops_replay":
            data = ledger.counterfactual_replay(
                sid,
                simulated_cap_usd=float(args.get("simulated_cap_usd", 1.5)),
                simulated_max_repeats=int(args.get("simulated_max_repeats", 3)),
            )
        else:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown tool: {name}"}}
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"content": [{"type": "text", "text": json.dumps(data, indent=2)}]},
        }
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def serve_stdio(state_dir: str | Path, budget_cap_usd: float = 5.0) -> int:
    ledger = FinOpsLedger(state_dir=state_dir, budget_cap_usd=budget_cap_usd)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        resp = handle_rpc_request(json.loads(line), ledger)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0
