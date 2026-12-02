"""Unit tests for claude-code-finops."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from claude_code_finops.ledger import FinOpsLedger, compute_cost_usd  # noqa: E402


class TestFinOpsLedger(unittest.TestCase):
    def test_cost_math(self) -> None:
        cost = compute_cost_usd("claude-opus-4", input_tokens=100_000, output_tokens=10_000)
        self.assertAlmostEqual(cost, 1.5 + 0.75, places=6)

    def test_usd_cap_blocks_pretooluse(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = FinOpsLedger(tmp, budget_cap_usd=1.00, max_repeats=4)
            ledger.record_usage("s1", "Bash", {"command": "pytest"}, "claude-opus-4", 100_000, 10_000)
            res = ledger.check_pretooluse("s1", "Bash", {"command": "git status"})
            self.assertFalse(res.allowed)
            self.assertIn("Budget cap reached", res.reason)

    def test_runaway_loop_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = FinOpsLedger(tmp, budget_cap_usd=50.00, max_repeats=3)
            cmd = {"command": "npm test"}
            for _ in range(3):
                ledger.record_usage("s2", "Bash", cmd, "claude-haiku-4", 1000, 200)
            res = ledger.check_pretooluse("s2", "Bash", cmd)
            self.assertFalse(res.allowed)
            self.assertIn("Runaway loop detected", res.reason)

            # Different tool call resets loop concern cleanly when budget remains
            ledger.record_usage("s2", "Bash", {"command": "git diff"}, "claude-haiku-4", 500, 100)
            res_ok = ledger.check_pretooluse("s2", "Bash", cmd)
            self.assertTrue(res_ok.allowed)


if __name__ == "__main__":
    unittest.main()
