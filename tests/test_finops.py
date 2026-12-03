"""Comprehensive test suite for claude-code-finops (SQLite WAL, 80/100 gates, replay, CSV, MCP)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from claude_code_finops.cli import cmd_init  # noqa: E402
from claude_code_finops.ledger import FinOpsLedger, compute_cost_usd  # noqa: E402
from claude_code_finops.mcp_server import handle_rpc_request  # noqa: E402


class _InitArgs:
    def __init__(self, workspace: str) -> None:
        self.workspace = workspace
        self.cap_usd = 5.0
        self.max_repeats = 4


class TestFinOpsSuite(unittest.TestCase):
    def test_cost_math(self) -> None:
        cost = compute_cost_usd("claude-opus-4", input_tokens=100_000, output_tokens=10_000)
        self.assertAlmostEqual(cost, 2.25, places=6)

    def test_soft_warn_at_80pct_and_hard_block_at_100pct(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = FinOpsLedger(tmp, budget_cap_usd=1.00, warn_ratio=0.80, max_repeats=4)
            # $0.85 spent -> allowed with soft warning
            ledger.record_usage("s1", "Bash", {"command": "pytest"}, "claude-sonnet-4", 100_000, 36_667)
            warn_res = ledger.check_pretooluse("s1", "Bash", {"command": "git status"})
            self.assertTrue(warn_res.allowed)
            self.assertIsNotNone(warn_res.warning)

            # Push past $1.00 -> hard block
            ledger.record_usage("s1", "Bash", {"command": "npm build"}, "claude-sonnet-4", 50_000, 10_000)
            block_res = ledger.check_pretooluse("s1", "Bash", {"command": "git status"})
            self.assertFalse(block_res.allowed)
            self.assertIn("Budget cap reached", block_res.reason)

    def test_runaway_loop_per_agent_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = FinOpsLedger(tmp, budget_cap_usd=50.0, max_repeats=3)
            cmd = {"command": "npm test"}
            for _ in range(3):
                ledger.record_usage("s2", "Bash", cmd, "claude-haiku-4", 1000, 200, agent_id="worker-a")
            res_a = ledger.check_pretooluse("s2", "Bash", cmd, agent_id="worker-a")
            res_b = ledger.check_pretooluse("s2", "Bash", cmd, agent_id="worker-b")
            self.assertFalse(res_a.allowed)
            self.assertTrue(res_b.allowed)

    def test_sha256_chain_counterfactual_replay_and_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = FinOpsLedger(tmp, budget_cap_usd=20.0, max_repeats=10)
            for i in range(5):
                ledger.record_usage("s3", "Bash", {"command": f"step-{i}"}, "claude-opus-4", 40_000, 5_000)
            summary = ledger.session_summary("s3")
            self.assertTrue(summary["sha256_chain_valid"])
            self.assertEqual(summary["events"], 5)

            replay = ledger.counterfactual_replay("s3", simulated_cap_usd=1.50, simulated_max_repeats=3)
            self.assertIsNotNone(replay["halted_at_event"])
            self.assertGreater(replay["estimated_savings_usd"], 0.0)

            csv_path = ledger.export_csv("s3", Path(tmp) / "out.csv")
            self.assertTrue(csv_path.exists())
            self.assertIn("receipt_sha256", csv_path.read_text(encoding="utf-8"))

    def test_idempotent_claude_init_and_mcp_rpc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cmd_init(_InitArgs(tmp))
            cmd_init(_InitArgs(tmp))  # Second run must not duplicate hooks
            settings = json.loads((Path(tmp) / ".claude" / "settings.json").read_text(encoding="utf-8"))
            self.assertEqual(len(settings["hooks"]["PreToolUse"]), 1)

            ledger = FinOpsLedger(Path(tmp) / ".claude" / "finops")
            resp = handle_rpc_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, ledger)
            self.assertEqual(len(resp["result"]["tools"]), 2)


if __name__ == "__main__":
    unittest.main()
