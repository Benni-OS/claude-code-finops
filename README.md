<div align="center">

<img src="assets/banner_header.png" width="100%"/>

<br/>

[![Tests](https://img.shields.io/badge/Tests-5%20Passed-00C853?style=for-the-badge&logo=pytest&logoColor=white)](#-quickstart)
[![Python](https://img.shields.io/badge/Python-3.10+-7000FF?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/Runtime%20Deps-Zero%20Stdlib-00D4FF?style=for-the-badge)](#-why-claude-code-finops)
[![MCP](https://img.shields.io/badge/MCP-JSON--RPC%202.0-10A37F?style=for-the-badge)](#-architecture)
[![License: MIT](https://img.shields.io/badge/License-MIT-00C853?style=for-the-badge&logo=opensourceinitiative&logoColor=white)](LICENSE)
[![Benni OS](https://img.shields.io/badge/Benni%20OS-benni--os.net-0D0D0D?style=for-the-badge)](https://benni-os.net)

<br/>

> **Zero-Dependency Real-Time USD Budget Capper, Runaway-Loop Circuit Breaker & SHA-256 FinOps Ledger for Anthropic Claude Code.**  
> Sub-millisecond `PreToolUse` / `PostToolUse` enforcement stopping $500+ surprise API bills and infinite fix-fail retry spirals in pure Python 3.10+ stdlib.

</div>

---

## ⚡ Why `claude-code-finops`?

Prompt-based budget rules inside `CLAUDE.md` fail the moment an autonomous coding agent enters an infinite retry spiral. Every repeated `Bash` or `Edit` cycle re-sends the growing context window, turning a $2 task into a $500+ API bill overnight.

**`claude-code-finops`** enforces deterministic economic boundaries directly inside Claude Code's native lifecycle hooks:

- **80% Soft Warn / 100% Hard USD Caps (`--cap-usd`)** — Tracks per-session and per-subagent spend in SQLite3 WAL across `claude-opus-4`, `claude-sonnet-4`, and `claude-haiku-4`, injecting soft warnings at 80% and hard-blocking (`exit code 2`) at 100%.
- **Per-Agent Runaway Loop Circuit Breaker (`--max-repeats`)** — Hashes every tool invocation (`tool_name` + `tool_input`) per `agent_id` and halts consecutive identical retry spirals before they burn budget.
- **$0.00 Counterfactual Replay & CSV Export** — Re-simulate past `.claude/finops/finops.db` sessions under tighter USD caps (`claude-finops replay --cap-usd 1.50`) or export CFO-ready CSVs (`claude-finops export`).
- **One-Command Idempotent Injection (`claude-finops init`) & Native MCP Server (`claude-finops mcp`)** — Safely wires `.claude/settings.json` and exposes `finops_status` + `finops_replay` over stdio JSON-RPC 2.0.

---

## 🏗️ Architecture

```text
  Anthropic Claude Code CLI / Subagents
         │
         ├──► PreToolUse Hook (stdin JSON) ──► Check cumulative USD & consecutive repeats
         │                                     ├─► Within limits  ─► exit 0 (allow)
         │                                     └─► Cap/Loop hit   ─► exit 2 (hard block)
         │
         └──► PostToolUse Hook (stdin JSON) ─► Compute model cost & append SHA-256 ledger
```

---

## 🚀 Quickstart

```bash
git clone https://github.com/Benni-OS/claude-code-finops.git
cd claude-code-finops
pip install -e .
python -m unittest discover -s tests -p "test_*.py" -v
```

Add to `.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|Read|Write|Edit",
        "hooks": [{ "type": "command", "command": "claude-finops hook --event PreToolUse --cap-usd 5.00 --max-repeats 4" }]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Bash|Read|Write|Edit",
        "hooks": [{ "type": "command", "command": "claude-finops hook --event PostToolUse" }]
      }
    ]
  }
}
```

Inspect live session spend at any time:

```bash
claude-finops status --session-id default
```

---

## Production Packs, B2B Hardening & Sponsor the Lab

All core tooling in this repository remains **100% open source under the MIT License**. To fund ongoing GPU benchmarks and support teams running autonomous coding agents in production, we offer:

1. **Sovereign Policy & Red-Team Pro Pack ($49):** Pre-built `PreToolUse` guardrails for OWASP LLM Top 10, `.env`/secret exfiltration, Terraform/AWS/Kubernetes destructive ops, and CI/CD adversarial probe suites. [Get Instant Access on Gumroad ($49)](https://bennie6.gumroad.com/l/monxqo) or contact `bennialencar@benni-os.net`.
2. **Live Reality Lock Sandbox (Free):** Test deterministic verification invariants across 8 engineering domains at [benni-master-os.bennialencar.workers.dev](https://benni-master-os.bennialencar.workers.dev/).
3. **B2B Hardening & Custom Domain Packs:** Book a 30-minute pilot & architecture review via `bennialencar@benni-os.net` ([Systems & Services](https://benni-os.net/portfolio/#services)).
4. **Sponsor the Open-Source Research Lab:** Found this toolkit valuable in production? Fund reproducible benchmarks and new MIT releases via PayPal (`alencaroyale@gmail.com`) or by starring the repo.

- **License:** [MIT License](LICENSE)
- **Author:** Benni Alencar (`bennialencar@benni-os.net`)
- **Architecture:** Benni Master OS v9.4 Tier-0 Governance Standard

<div align="center">

<img src="assets/banner_footer.png" width="100%"/>

**claude-code-finops** — *Zero-Dependency USD Budget Capper & Loop Circuit Breaker for Claude Code* • [benni-os.net](https://benni-os.net) • `MIT License`

</div>
