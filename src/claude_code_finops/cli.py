"""CLI, idempotent .claude/ injector, counterfactual replay, and MCP entrypoint."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .ledger import FinOpsLedger
from .mcp_server import serve_stdio


def _default_state_dir() -> Path:
    return Path(os.getenv("CLAUDE_FINOPS_DIR", ".claude/finops"))


def cmd_hook(args: argparse.Namespace) -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        return 0
    payload = json.loads(raw)
    session_id = str(payload.get("session_id", "default"))
    agent_id = str(payload.get("agent_id", "main"))
    tool_name = str(payload.get("tool_name", ""))
    tool_input = payload.get("tool_input") or {}
    ledger = FinOpsLedger(
        state_dir=_default_state_dir(),
        budget_cap_usd=float(os.getenv("CLAUDE_FINOPS_CAP_USD", str(args.cap_usd))),
        max_repeats=int(os.getenv("CLAUDE_FINOPS_MAX_REPEATS", str(args.max_repeats))),
    )

    if args.event == "PreToolUse":
        res = ledger.check_pretooluse(session_id, tool_name, tool_input, agent_id=agent_id)
        if not res.allowed:
            sys.stderr.write(f"[CLAUDE-FINOPS BLOCK] {res.reason}\n")
            return 2
        if res.warning:
            sys.stdout.write(json.dumps({"additionalContext": res.warning}) + "\n")
        return 0

    usage = payload.get("usage") or {}
    ledger.record_usage(
        session_id=session_id,
        tool_name=tool_name,
        tool_input=tool_input,
        model=str(payload.get("model", "claude-sonnet-4")),
        input_tokens=int(usage.get("input_tokens", 0)),
        output_tokens=int(usage.get("output_tokens", 0)),
        agent_id=agent_id,
    )
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.workspace).resolve()
    claude_dir = root / ".claude"
    claude_dir.mkdir(parents=True, exist_ok=True)
    settings_path = claude_dir / "settings.json"
    data = json.loads(settings_path.read_text(encoding="utf-8")) if settings_path.exists() else {}
    hooks = data.setdefault("hooks", {})
    pre = hooks.setdefault("PreToolUse", [])
    post = hooks.setdefault("PostToolUse", [])

    pre_cmd = f"claude-finops hook --event PreToolUse --cap-usd {args.cap_usd} --max-repeats {args.max_repeats}"
    post_cmd = "claude-finops hook --event PostToolUse"

    if not any("claude-finops" in json.dumps(item) for item in pre):
        pre.append({"matcher": "Bash|Read|Write|Edit", "hooks": [{"type": "command", "command": pre_cmd}]})
    if not any("claude-finops" in json.dumps(item) for item in post):
        post.append({"matcher": "Bash|Read|Write|Edit", "hooks": [{"type": "command", "command": post_cmd}]})

    settings_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Injected claude-code-finops hooks into {settings_path}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    ledger = FinOpsLedger(state_dir=_default_state_dir(), budget_cap_usd=args.cap_usd)
    print(json.dumps(ledger.session_summary(args.session_id), indent=2))
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    ledger = FinOpsLedger(state_dir=_default_state_dir())
    print(json.dumps(ledger.counterfactual_replay(args.session_id, args.cap_usd, args.max_repeats), indent=2))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    ledger = FinOpsLedger(state_dir=_default_state_dir())
    out = ledger.export_csv(args.session_id, args.out)
    print(f"Exported FinOps CSV to {out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="claude-finops")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Idempotently inject claude-code-finops into .claude/settings.json.")
    p_init.add_argument("--workspace", default=".")
    p_init.add_argument("--cap-usd", type=float, default=5.0)
    p_init.add_argument("--max-repeats", type=int, default=4)
    p_init.set_defaults(func=cmd_init)

    p_hook = sub.add_parser("hook", help="Handle Claude Code PreToolUse or PostToolUse stdin JSON.")
    p_hook.add_argument("--event", choices=["PreToolUse", "PostToolUse"], default="PreToolUse")
    p_hook.add_argument("--cap-usd", type=float, default=5.0)
    p_hook.add_argument("--max-repeats", type=int, default=4)
    p_hook.set_defaults(func=cmd_hook)

    p_status = sub.add_parser("status", help="Print session spend summary and SHA-256 chain status.")
    p_status.add_argument("--session-id", default="default")
    p_status.add_argument("--cap-usd", type=float, default=5.0)
    p_status.set_defaults(func=cmd_status)

    p_replay = sub.add_parser("replay", help="Run $0.00 counterfactual budget replay on past session traces.")
    p_replay.add_argument("--session-id", default="default")
    p_replay.add_argument("--cap-usd", type=float, default=1.5)
    p_replay.add_argument("--max-repeats", type=int, default=3)
    p_replay.set_defaults(func=cmd_replay)

    p_export = sub.add_parser("export", help="Export session FinOps ledger to CSV.")
    p_export.add_argument("--session-id", default="default")
    p_export.add_argument("--out", default="finops_report.csv")
    p_export.set_defaults(func=cmd_export)

    p_mcp = sub.add_parser("mcp", help="Run native stdio JSON-RPC 2.0 MCP server.")
    p_mcp.add_argument("--cap-usd", type=float, default=5.0)
    p_mcp.set_defaults(func=lambda a: serve_stdio(_default_state_dir(), budget_cap_usd=a.cap_usd))

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
