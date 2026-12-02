"""CLI and Claude Code hook entrypoint for claude-code-finops."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .ledger import FinOpsLedger


def _default_state_dir() -> Path:
    return Path(os.getenv("CLAUDE_FINOPS_DIR", ".claude/finops"))


def cmd_hook(args: argparse.Namespace) -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        return 0
    payload = json.loads(raw)
    session_id = str(payload.get("session_id", "default"))
    tool_name = str(payload.get("tool_name", ""))
    tool_input = payload.get("tool_input") or {}
    ledger = FinOpsLedger(
        state_dir=_default_state_dir(),
        budget_cap_usd=float(os.getenv("CLAUDE_FINOPS_CAP_USD", str(args.cap_usd))),
        max_repeats=int(os.getenv("CLAUDE_FINOPS_MAX_REPEATS", str(args.max_repeats))),
    )

    if args.event == "PreToolUse":
        res = ledger.check_pretooluse(session_id, tool_name, tool_input)
        if not res.allowed:
            sys.stderr.write(f"[CLAUDE-FINOPS BLOCK] {res.reason}\n")
            return 2
        return 0

    usage = payload.get("usage") or {}
    ledger.record_usage(
        session_id=session_id,
        tool_name=tool_name,
        tool_input=tool_input,
        model=str(payload.get("model", "claude-sonnet-4")),
        input_tokens=int(usage.get("input_tokens", 0)),
        output_tokens=int(usage.get("output_tokens", 0)),
    )
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    ledger = FinOpsLedger(state_dir=_default_state_dir(), budget_cap_usd=args.cap_usd)
    print(json.dumps(ledger.session_summary(args.session_id), indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="claude-finops")
    sub = parser.add_subparsers(dest="command", required=True)

    p_hook = sub.add_parser("hook", help="Handle Claude Code PreToolUse or PostToolUse stdin JSON.")
    p_hook.add_argument("--event", choices=["PreToolUse", "PostToolUse"], default="PreToolUse")
    p_hook.add_argument("--cap-usd", type=float, default=5.0)
    p_hook.add_argument("--max-repeats", type=int, default=4)
    p_hook.set_defaults(func=cmd_hook)

    p_status = sub.add_parser("status", help="Print session spend summary.")
    p_status.add_argument("--session-id", default="default")
    p_status.add_argument("--cap-usd", type=float, default=5.0)
    p_status.set_defaults(func=cmd_status)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
