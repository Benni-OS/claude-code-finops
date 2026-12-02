# claude-code-finops

**Zero-Dependency Real-Time USD Budget Capper, Runaway-Loop Circuit Breaker & SHA-256 FinOps Ledger for Claude Code.**

Stop surprise $500+ API bills from runaway agent loops and subagent explosions. `claude-code-finops` hooks directly into Claude Code's native `PreToolUse` and `PostToolUse` lifecycle events to enforce hard USD caps and identical-call loop limits on local CPU in under 1 millisecond.

## Features

1. **Hard USD Session Caps:** Tracks cumulative token spend across `claude-opus-4`, `claude-sonnet-4`, and `claude-haiku-4` and blocks execution (`exit code 2`) the instant a session hits its dollar limit.
2. **Runaway Loop Circuit Breaker:** Detects consecutive identical tool calls and halts infinite retry spirals before they burn context or API budget.
3. **SHA-256 Chained Ledger:** Every tool call is hash-chained (`prev_sha256` -> `receipt_sha256`) in `.claude/finops/finops_ledger.jsonl` for zero-cost post-mortem audits.

## Quickstart

```bash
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

## Production Packs, B2B Hardening & Sponsor the Lab

All core tooling in this repository remains **100% open source under the MIT License**. To fund ongoing GPU benchmarks and support teams running autonomous coding agents in production, we offer:

1. **Sovereign Policy & Red-Team Pro Pack ($49):** Pre-built `PreToolUse` guardrails for OWASP LLM Top 10, `.env`/secret exfiltration, Terraform/AWS/Kubernetes destructive ops, and CI/CD adversarial probe suites. [Get Instant Access on Gumroad ($49)](https://bennie6.gumroad.com/l/monxqo) or contact `bennialencar@benni-os.net`.
2. **Live Reality Lock Sandbox (Free):** Test deterministic verification invariants across 8 engineering domains at [benni-master-os.bennialencar.workers.dev](https://benni-master-os.bennialencar.workers.dev/).
3. **B2B Hardening & Custom Domain Packs:** Book a 30-minute pilot & architecture review via `bennialencar@benni-os.net` ([Systems & Services](https://benni-os.net/portfolio/#services)).
4. **Sponsor the Open-Source Research Lab:** Found this toolkit valuable in production? Fund reproducible benchmarks and new MIT releases via PayPal (`alencaroyale@gmail.com`) or by starring the repo.

- **License:** [MIT License](LICENSE)
- **Author:** Benni Alencar (`bennialencar@benni-os.net`)
