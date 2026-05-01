# card-agent

**Time-aware neuro-symbolic credit card recommendation agent.**
CMU 11-766 Project — Jiayi Huang & Yi Yang

A multi-agent system that recommends credit cards by combining:

- **Live RAG** from Doctor of Credit + US Credit Card Guide (~200 chunks, updated on every crawl)
- **Historical trends** from Wayback Machine (2,800+ data points across 236 cards, 2019–2026)
- **Symbolic constraint verifier** (Chase 5/24, Citi 8/65, Amex lifetime, min-spend feasibility, velocity)
- **LLM planner** (GPT-4o-mini) that proposes candidates, verified deterministically
- **Decision-tree simulator** showing optimal multi-card application paths
- **Trend plots** highlighting cards at all-time high signup bonuses

---

## Installation

```bash
# Clone
git clone https://github.com/Jiayihua2001/card_agent.git
cd card_agent

# Install (editable mode)
pip install -e .

# Or with all optional extras
pip install -e ".[all]"
```

### Requirements

- Python ≥ 3.10
- ~1 GB disk for ChromaDB + sentence-transformers models
- Optional: `OPENAI_API_KEY` (for real LLM planner — falls back to mock if unset)
- Optional: `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET` (for Reddit crawler)

---

## Quick start

```bash
# 1. Populate the RAG store (first time, ~2 min — scrapes DoC + USCCG live)
card-agent ingest

# 2. Build historical trend database (~10 min — scrapes 80 Wayback snapshots)
card-agent trends build

# 3. Run a recommendation for the demo user
export OPENAI_API_KEY=sk-...
card-agent run --query "What travel card should I apply for?"
```

Outputs the recommendation, constraint violations, decision tree, and `trend_plots.png`.

---

## CLI commands

| Command | Description |
|---------|-------------|
| `card-agent ingest` | Full ingest (DoC + USCCG live crawl → ChromaDB) |
| `card-agent refresh` | Incremental crawl + upsert new data |
| `card-agent query "<q>"` | Semantic search the RAG store |
| `card-agent stats` | Show RAG store statistics |
| `card-agent trends build` | Build bonus trends from Wayback Machine |
| `card-agent trends show <card>` | Show historical trend for a card |
| `card-agent trends summary` | All cards' trend summary table |
| `card-agent plot <card> ...` | Generate trend chart PNG |
| `card-agent run --query "..."` | Run the full recommendation pipeline |
| `card-agent validate` | Validate picks against Doctor of Credit's ranked list |
| `card-agent test-users` | Show the 6 benchmark user profiles |

Run `card-agent <command> --help` for per-command options.

---

## Architecture

```
User Query
    ↓
State Manager (WalletSnapshot: 5/24, held cards, spend)
    ↓
Temporal RAG (ChromaDB + sentence-transformers)
    ├── Doctor of Credit best-offers page
    ├── US Credit Card Guide (per-issuer + per-card pages)
    └── Historical bonus trends (Wayback Machine)
    ↓
Planner Agent (GPT-4o-mini)
    → Outputs structured JSON card candidates
    ↓
Constraint Verifier (deterministic symbolic engine)
    → Enforces 8 banking rules, computes exact EV
    ↓
Timeline Simulator (6-month decision tree)
    → Optimal multi-card application sequence
    ↓
Trend Plotter (matplotlib)
    → Visual bonus history for top recommendations
    ↓
Final Recommendation + plot + reminders
```

### Key design principle

**The LLM proposes; the symbolic verifier decides.** The LLM is creative but can hallucinate (wrong 5/24 math, stale card data). The verifier is deterministic and always correct. This neuro-symbolic split is the project's contribution.

---

## Module reference

| Module | Role |
|--------|------|
| [models.py](models.py) | Core dataclasses (UserProfile, CreditCard, WalletSnapshot) |
| [state_manager.py](state_manager.py) | Agent 1 — builds wallet snapshot, prunes context |
| [rag_pipeline.py](rag_pipeline.py) | Unified RAG workflow (ingest + query + refresh) |
| [data_crawler.py](data_crawler.py) | Live web scrapers (DoC, USCCG, Reddit) |
| [rag_card_source.py](rag_card_source.py) | RAG-backed card lookup (replaces static DB) |
| [historical_trends.py](historical_trends.py) | Wayback Machine trend builder |
| [plot_trends.py](plot_trends.py) | Matplotlib trend charts |
| [planner_agent.py](planner_agent.py) | Agent 3 — GPT-4o-mini planner |
| [constraint_verifier.py](constraint_verifier.py) | Symbolic rule engine |
| [simulator.py](simulator.py) | Decision-tree simulator |
| [reminder_agent.py](reminder_agent.py) | Lifecycle management (fees, deadlines) |
| [orchestrator.py](orchestrator.py) | Wires everything together |
| [validate_against_doc.py](validate_against_doc.py) | Cross-reference vs DoC rankings |
| [cli.py](cli.py) | Unified command-line interface |

---

## Data sources

All live, no API keys required (except optional LLM):

- **Doctor of Credit** — best-offers page, scraped live (93 cards, structured parsing: bonus, fee, min spend, expiry, rank)
- **US Credit Card Guide** — homepage + 9 issuer category pages + 25 card detail pages (trend context, bilingual)
- **Wayback Machine** — 80 monthly archived DoC snapshots (historical bonus data 2019–2026)
- **Reddit** (optional) — r/churning + r/creditcards via PRAW

---

## Programmatic usage

```python
from state_manager import create_demo_profile
from orchestrator import CreditCardOrchestrator
from datetime import date

user = create_demo_profile()
orch = CreditCardOrchestrator(user=user)
result = orch.run(query="Best travel card?", ref_date=date.today())

print(result["best_card"])         # {'card_id': ..., 'rationale': ...}
print(result["best_ev"])           # first-year EV in USD
print(result["simulation"])        # decision tree + optimal path
print(result["trend_plot"])        # path to generated PNG
```

---

## Benchmarking

The repo includes 6 test user profiles in [test_users.json](test_users.json) spanning
diverse scenarios (international student, churner, budget-conscious mom, new grad, etc.).

Use these to benchmark other LLMs/agents:

```bash
card-agent test-users   # lists all 6 profiles with queries + our recommendations
```

---

## Development

```bash
# Install dev deps
pip install -e ".[dev]"

# Format + lint
black .
ruff check .

# Tests (when added)
pytest
```

---

## License

MIT — see [LICENSE](LICENSE).

## Citation

If you use this work, please cite:

```bibtex
@misc{huang2026cardagent,
  title  = {Time-Aware Neuro-Symbolic Credit Card Recommendation Agent},
  author = {Huang, Jiayi and Yang, Yi},
  year   = {2026},
  note   = {CMU 11-766 Project},
  url    = {https://github.com/Jiayihua2001/card_agent},
}
```
