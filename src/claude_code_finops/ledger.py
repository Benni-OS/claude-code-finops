"""Core FinOps ledger, USD pricing table, and runaway-loop circuit breaker."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# USD per 1M tokens (input, output)
MODEL_RATES_PER_M: dict[str, tuple[float, float]] = {
    "claude-opus-4": (15.0, 75.0),
    "claude-sonnet-4": (3.0, 15.0),
    "claude-haiku-4": (0.8, 4.0),
}


@dataclass(frozen=True)
class GateResult:
    allowed: bool
    reason: str
    spent_usd: float
    cap_usd: float
    consecutive_repeats: int


def compute_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    key = "claude-sonnet-4"
    low = model.lower()
    if "opus" in low:
        key = "claude-opus-4"
    elif "haiku" in low:
        key = "claude-haiku-4"
    in_rate, out_rate = MODEL_RATES_PER_M[key]
    return (max(0, input_tokens) * in_rate + max(0, output_tokens) * out_rate) / 1_000_000.0


class FinOpsLedger:
    """Atomic JSONL FinOps & loop-detection ledger per session."""

    def __init__(self, state_dir: str | Path, budget_cap_usd: float = 5.0, max_repeats: int = 4) -> None:
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.ledger_path = self.state_dir / "finops_ledger.jsonl"
        self.budget_cap_usd = budget_cap_usd
        self.max_repeats = max_repeats

    def _read_events(self, session_id: str) -> list[dict[str, Any]]:
        if not self.ledger_path.exists():
            return []
        events: list[dict[str, Any]] = []
        for line in self.ledger_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            ev = json.loads(line)
            if ev.get("session_id") == session_id:
                events.append(ev)
        return events

    def record_usage(
        self,
        session_id: str,
        tool_name: str,
        tool_input: dict[str, Any],
        model: str = "claude-sonnet-4",
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> float:
        cost = compute_cost_usd(model, input_tokens, output_tokens)
        sig = hashlib.sha256(
            json.dumps({"t": tool_name, "i": tool_input}, sort_keys=True).encode("utf-8")
        ).hexdigest()[:16]
        prev = self._read_events(session_id)
        prev_hash = prev[-1]["receipt_sha256"] if prev else "GENESIS"
        payload = {
            "session_id": session_id,
            "tool_name": tool_name,
            "call_sig": sig,
            "model": model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_usd": round(cost, 8),
            "prev_sha256": prev_hash,
        }
        receipt = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
        payload["receipt_sha256"] = receipt
        with self.ledger_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload) + "\n")
        return cost

    def session_summary(self, session_id: str) -> dict[str, Any]:
        events = self._read_events(session_id)
        spent = sum(float(e.get("cost_usd", 0.0)) for e in events)
        in_tok = sum(int(e.get("input_tokens", 0)) for e in events)
        out_tok = sum(int(e.get("output_tokens", 0)) for e in events)
        return {
            "session_id": session_id,
            "events": len(events),
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "spent_usd": round(spent, 6),
            "cap_usd": self.budget_cap_usd,
        }

    def check_pretooluse(self, session_id: str, tool_name: str, tool_input: dict[str, Any]) -> GateResult:
        events = self._read_events(session_id)
        spent = sum(float(e.get("cost_usd", 0.0)) for e in events)
        if spent >= self.budget_cap_usd:
            return GateResult(
                allowed=False,
                reason=f"Budget cap reached (${spent:.4f} >= ${self.budget_cap_usd:.2f}).",
                spent_usd=spent,
                cap_usd=self.budget_cap_usd,
                consecutive_repeats=0,
            )

        sig = hashlib.sha256(
            json.dumps({"t": tool_name, "i": tool_input}, sort_keys=True).encode("utf-8")
        ).hexdigest()[:16]
        repeats = 0
        for ev in reversed(events):
            if ev.get("call_sig") == sig:
                repeats += 1
            else:
                break

        if repeats >= self.max_repeats:
            return GateResult(
                allowed=False,
                reason=f"Runaway loop detected ({repeats} identical consecutive {tool_name} calls).",
                spent_usd=spent,
                cap_usd=self.budget_cap_usd,
                consecutive_repeats=repeats,
            )

        return GateResult(
            allowed=True,
            reason="Within USD budget and loop thresholds.",
            spent_usd=spent,
            cap_usd=self.budget_cap_usd,
            consecutive_repeats=repeats,
        )
