"""Core FinOps ledger, 80/100 budget thresholds, loop breaker, and counterfactual replay."""

from __future__ import annotations

import contextlib
import csv
import hashlib
import json
import sqlite3
import time
from collections.abc import Iterator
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
    warning: str | None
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
    """SQLite WAL + SHA-256 chained JSONL FinOps ledger with per-agent caps and replay."""

    def __init__(
        self,
        state_dir: str | Path,
        budget_cap_usd: float = 5.0,
        warn_ratio: float = 0.80,
        max_repeats: int = 4,
    ) -> None:
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.ledger_path = self.state_dir / "finops_ledger.jsonl"
        self.db_path = self.state_dir / "finops.db"
        self.budget_cap_usd = budget_cap_usd
        self.warn_ratio = warn_ratio
        self.max_repeats = max_repeats
        self._init_db()

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS spend_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    session_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    call_sig TEXT NOT NULL,
                    model TEXT NOT NULL,
                    input_tokens INTEGER NOT NULL,
                    output_tokens INTEGER NOT NULL,
                    cost_usd REAL NOT NULL,
                    prev_sha256 TEXT NOT NULL,
                    receipt_sha256 TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_session ON spend_events(session_id, id);")

    def _read_events(self, session_id: str, agent_id: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            if agent_id:
                rows = conn.execute(
                    "SELECT * FROM spend_events WHERE session_id = ? AND agent_id = ? ORDER BY id ASC",
                    (session_id, agent_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM spend_events WHERE session_id = ? ORDER BY id ASC",
                    (session_id,),
                ).fetchall()
        return [dict(r) for r in rows]

    def record_usage(
        self,
        session_id: str,
        tool_name: str,
        tool_input: dict[str, Any],
        model: str = "claude-sonnet-4",
        input_tokens: int = 0,
        output_tokens: int = 0,
        agent_id: str = "main",
    ) -> float:
        cost = compute_cost_usd(model, input_tokens, output_tokens)
        sig = hashlib.sha256(
            json.dumps({"t": tool_name, "i": tool_input}, sort_keys=True).encode("utf-8")
        ).hexdigest()[:16]
        prev = self._read_events(session_id)
        prev_hash = prev[-1]["receipt_sha256"] if prev else "GENESIS"
        now = time.time()
        payload = {
            "ts": round(now, 4),
            "session_id": session_id,
            "agent_id": agent_id,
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

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO spend_events
                (ts, session_id, agent_id, tool_name, call_sig, model, input_tokens, output_tokens, cost_usd, prev_sha256, receipt_sha256)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["ts"],
                    session_id,
                    agent_id,
                    tool_name,
                    sig,
                    model,
                    input_tokens,
                    output_tokens,
                    payload["cost_usd"],
                    prev_hash,
                    receipt,
                ),
            )
        with self.ledger_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload) + "\n")
        return cost

    def verify_chain(self, session_id: str) -> tuple[bool, int]:
        events = self._read_events(session_id)
        expected_prev = "GENESIS"
        for ev in events:
            if ev["prev_sha256"] != expected_prev:
                return False, len(events)
            check_payload = {
                "ts": ev["ts"],
                "session_id": ev["session_id"],
                "agent_id": ev["agent_id"],
                "tool_name": ev["tool_name"],
                "call_sig": ev["call_sig"],
                "model": ev["model"],
                "input_tokens": ev["input_tokens"],
                "output_tokens": ev["output_tokens"],
                "cost_usd": ev["cost_usd"],
                "prev_sha256": ev["prev_sha256"],
            }
            digest = hashlib.sha256(json.dumps(check_payload, sort_keys=True).encode("utf-8")).hexdigest()
            if digest != ev["receipt_sha256"]:
                return False, len(events)
            expected_prev = ev["receipt_sha256"]
        return True, len(events)

    def session_summary(self, session_id: str) -> dict[str, Any]:
        events = self._read_events(session_id)
        spent = sum(float(e["cost_usd"]) for e in events)
        in_tok = sum(int(e["input_tokens"]) for e in events)
        out_tok = sum(int(e["output_tokens"]) for e in events)
        by_agent: dict[str, float] = {}
        for ev in events:
            aid = ev["agent_id"]
            by_agent[aid] = round(by_agent.get(aid, 0.0) + float(ev["cost_usd"]), 6)
        valid_chain, count = self.verify_chain(session_id)
        return {
            "session_id": session_id,
            "events": count,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "spent_usd": round(spent, 6),
            "cap_usd": self.budget_cap_usd,
            "utilization_pct": round((spent / self.budget_cap_usd) * 100, 2) if self.budget_cap_usd > 0 else 0.0,
            "by_agent_usd": by_agent,
            "sha256_chain_valid": valid_chain,
        }

    def check_pretooluse(
        self,
        session_id: str,
        tool_name: str,
        tool_input: dict[str, Any],
        agent_id: str = "main",
    ) -> GateResult:
        events = self._read_events(session_id)
        spent = sum(float(e["cost_usd"]) for e in events)
        if spent >= self.budget_cap_usd:
            return GateResult(
                allowed=False,
                warning=None,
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
            if ev["agent_id"] == agent_id and ev["call_sig"] == sig:
                repeats += 1
            else:
                break

        if repeats >= self.max_repeats:
            return GateResult(
                allowed=False,
                warning=None,
                reason=f"Runaway loop detected ({repeats} identical consecutive {tool_name} calls for agent={agent_id}).",
                spent_usd=spent,
                cap_usd=self.budget_cap_usd,
                consecutive_repeats=repeats,
            )

        warning = None
        if self.budget_cap_usd > 0 and spent >= self.budget_cap_usd * self.warn_ratio:
            pct = (spent / self.budget_cap_usd) * 100
            warning = f"[CLAUDE-FINOPS WARN] Session budget at {pct:.1f}% (${spent:.4f}/${self.budget_cap_usd:.2f})."

        return GateResult(
            allowed=True,
            warning=warning,
            reason="Within USD budget and loop thresholds.",
            spent_usd=spent,
            cap_usd=self.budget_cap_usd,
            consecutive_repeats=repeats,
        )

    def counterfactual_replay(self, session_id: str, simulated_cap_usd: float, simulated_max_repeats: int = 3) -> dict[str, Any]:
        """$0.00 offline replay: simulate where a tighter cap or loop limit would halt spend."""
        events = self._read_events(session_id)
        running = 0.0
        repeats = 0
        last_sig = None
        halted_at_event = None
        halt_reason = None
        for idx, ev in enumerate(events, 1):
            if running >= simulated_cap_usd:
                halted_at_event = idx
                halt_reason = "simulated_cap_usd"
                break
            sig = ev["call_sig"]
            repeats = repeats + 1 if sig == last_sig else 1
            last_sig = sig
            if repeats > simulated_max_repeats:
                halted_at_event = idx
                halt_reason = "simulated_loop_breaker"
                break
            running += float(ev["cost_usd"])

        actual_total = sum(float(e["cost_usd"]) for e in events)
        saved = max(0.0, actual_total - running)
        return {
            "session_id": session_id,
            "total_events": len(events),
            "halted_at_event": halted_at_event,
            "halt_reason": halt_reason,
            "actual_spent_usd": round(actual_total, 6),
            "simulated_spent_usd": round(running, 6),
            "estimated_savings_usd": round(saved, 6),
        }

    def export_csv(self, session_id: str, out_path: str | Path) -> Path:
        events = self._read_events(session_id)
        dest = Path(out_path)
        fields = [
            "id", "ts", "session_id", "agent_id", "tool_name",
            "model", "input_tokens", "output_tokens", "cost_usd", "receipt_sha256",
        ]
        with dest.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(events)
        return dest
