# card_agent — Architecture

A time-aware, neuro-symbolic credit-card recommendation system. The LLM
proposes candidates, a symbolic verifier makes the final call. Live web
data (Doctor of Credit + FrequentMiler) grounds every number.

---

## Big picture

```
┌───────────┐    ┌───────────────┐    ┌──────────────┐    ┌──────────────┐
│  User     │──▶ │  FastAPI      │──▶ │ Planner LLM  │──▶ │ Constraint   │
│ (browser) │    │   api.py      │    │ (OpenAI /    │    │ Verifier     │
│           │    │               │    │  Anthropic)  │    │ (pure Python)│
└───────────┘    └───────┬───────┘    └──────┬───────┘    └──────┬───────┘
                         │                   │                   │
                    ┌────▼─────────┐   ┌─────▼────────┐    ┌─────▼────────┐
                    │ Live RAG     │   │ Card catalog │    │ Final ranking│
                    │ (ChromaDB +  │   │ + trends +   │    │ + violations │
                    │  scrapers)   │   │ wallet state │    │ + EV numbers │
                    └──────────────┘   └──────────────┘    └──────────────┘
```

**Neuro half** — the LLM (Planner) looks at your wallet, the live card
catalog, and trend analysis, and proposes 3–5 cards with reasoning.

**Symbolic half** — the Verifier applies hard banking rules (5/24, Amex
lifetime language, Sapphire 48-month, Marriott family restrictions,
min-spend feasibility, credit-score floor, issuer velocity limits) and
computes the deterministic Expected Value (EV). Nothing gets past it
that breaks a hard rule.

The frontend (in `../App/`) is a separate React/Vite SPA. It only talks
to `api.py` via HTTP — zero logic is duplicated.

---

## Request lifecycle

When you ask for a recommendation:

1. **`POST /recommend`** reaches FastAPI (`api.py`).
2. **State Manager** (`state_manager.py`) builds a `WalletSnapshot` of
   your held cards, 5/24 count, active bonus chases, upcoming annual
   fees — a snapshot of "where are you now."
3. **RAG pipeline** (`rag_pipeline.py`) semantic-searches the ChromaDB
   store for offers relevant to the query, filtered by the date window
   (temporal RAG — expired offers don't show).
4. **Card catalog** (`rag_card_source.py`) pulls the current list of
   cards from a hybrid source: live DoC scrape + curated overrides
   (`card_overrides.json`) + point valuations (`rrv_values.json`).
5. **Prefilter** drops cards you already hold, cards you can't have
   (hard-rule violators), and business cards when you have no business.
   The survivors are the top ~20 by EV, passed to the LLM.
6. **Planner Agent** (`planner_agent.py`) calls OpenAI or Anthropic,
   receives 3–5 candidate JSON objects with rationale.
7. **Constraint Verifier** (`constraint_verifier.py`) re-verifies each
   LLM pick against every hard/soft rule. Drops violators; attaches
   warnings; computes the final `net_ev`.
8. **Simulator** (`simulator.py`, lazy — only on `/simulate`) builds a
   6–12 month decision tree of optimal card sequences.
9. **Reminder Agent** (`reminder_agent.py`) generates deadline + fee
   alerts from the snapshot.
10. JSON response back to the frontend.

The `/rank` endpoint skips steps 3, 6, 8 entirely — pure symbolic, no
LLM, returns in ~40ms. The frontend fires both in parallel: `/rank`
populates the list instantly while `/recommend` takes ~10s and adds
LLM reasoning on top.

---

## File map

### Entry points

| File | Role |
|---|---|
| `api.py` | FastAPI app. Every HTTP endpoint lives here: `/health`, `/status`, `/cards`, `/cards/{id}`, `/trends`, `/trends/{name}`, `/query`, `/rank`, `/recommend`, `/simulate`, `/models`, `/validated`, `/plot/{file}`, `/users/demo`, `/admin/refresh`. Invoked via `uvicorn api:app`. |
| `cli.py` | Command-line interface. Registered as `card-agent` console script in `pyproject.toml`. Subcommands: `ingest`, `query`, `refresh`, `stats`, `trends {build,show,summary}`, `plot`, `run`, `validate`, `test-users`. |
| `main.py` | Legacy demo entry that walks through the full pipeline end-to-end. Useful for one-shot testing without the web UI. |
| `orchestrator.py` | Top-level pipeline wiring — used by `main.py` and `cli.py run`. Stitches State Manager → RAG → Planner → Verifier → Simulator → Reminder. |

### Core data layer

| File | Role |
|---|---|
| `models.py` | Dataclass definitions used everywhere: `CreditCard`, `UserProfile`, `HeldCard`, `WalletSnapshot`, `CardIssuer`, `UserType`, `GoalType`. The single source of truth for data shapes. |
| `state_manager.py` | Agent 1. Builds `WalletSnapshot` from `UserProfile` + today's date. Tracks 5/24 window, active bonus chases, upcoming annual fees. |

### RAG / data-ingest layer

| File | Role |
|---|---|
| `rag_pipeline.py` | ChromaDB-backed semantic search over knowledge chunks. Handles ingest, upsert, refresh, and temporal-filtered query. Used by `/query` and `/recommend`. |
| `rag_card_source.py` | Live card catalog. Merges DoC scrape + `card_overrides.json` + `rrv_values.json` into `CreditCard` objects. CPP valuation logic (points → USD) lives here. Exposed as `load_card_database()`. |
| `temporal_rag.py` | Defines `KnowledgeChunk` dataclass (an offer snippet with `valid_from` / `valid_to`). Consumed by `rag_pipeline.py` and `data_crawler.py`. |
| `data_crawler.py` | Scrapers. `DocCrawler` pulls Doctor of Credit best-offers page. USCreditCardGuide crawler also lives here. Output: `KnowledgeChunk` list for ingest. |

### Agents

| File | Role |
|---|---|
| `planner_agent.py` | Agent 3 (LLM). Dispatches to OpenAI or Anthropic based on model name. Builds the prompt (compact 20-card shortlist + wallet state + trend flags), parses JSON output. Provider auto-detection; graceful fallback to mock candidates when no key is set. |
| `constraint_verifier.py` | Agent 4 (symbolic — the core of "neuro-symbolic"). Hard rules: 5/24, Amex lifetime, Citi 8/65, Sapphire 48-month + ONE_SAPPHIRE, Marriott cross-family, Cap One Venture 48-month, business-card gate. Soft warnings: credit-score floor, min-spend feasibility, high velocity. Computes `net_ev` deterministically. |
| `simulator.py` | Agent 5. Multi-card decision tree over a 6–12 month horizon. Explores application sequences respecting all constraints. Exposed via `/simulate`. |
| `reminder_agent.py` | Agent 6. Surfaces deadlines (signup-bonus cutoffs, annual fee renewals, category-cap warnings) from the wallet snapshot. |

### Trend + plotting

| File | Role |
|---|---|
| `historical_trends.py` | Loads and queries `bonus_trends.json`. Matches a card name to its trend; returns current/high/average bonus, "is at all-time high" flag. Consumed by `/recommend` to feed the LLM trend context. |
| `plot_trends.py` | Matplotlib trend-line plots for recommended cards. Generates PNGs on demand. |

### Validators

| File | Role |
|---|---|
| `card_validator.py` | Schema validator. Normalizes every card into a full-schema entry with explicit nulls for unknown fields (vs. defaulted zeros). Exposed via `/validated` and `/validated/{id}`. Useful for auditing data quality. |
| `validate_against_doc.py` | Cross-validation script. Compares the agent's top picks against Doctor of Credit's live ranking. Run via `card-agent validate`. |

### Operations

| File | Role |
|---|---|
| `daily_refresh.py` | Cron-able refresh script. Re-scrapes DoC, upserts chunks into ChromaDB, appends today's snapshot to `bonus_trends.json`, writes `last_refresh.json` with run metadata. Also callable via `POST /admin/refresh`. |

### Legacy

| File | Role |
|---|---|
| `card_database.py` + `card_database.json` | The static v1 card DB — replaced by `rag_card_source.py`. Still referenced by `validate_against_doc.py` for cross-checking against the pre-live-scrape baseline. Safe to remove once `validate_against_doc.py` is ported. |

---

## Data files (JSON)

| File | Purpose | Mutability |
|---|---|---|
| `card_overrides.json` | Curated per-card metadata: fee, min spend, category multipliers, point CPP, lifetime flags, family tags, notes. Overrides DoC scrapes when both exist. Hand-maintained. | Manual |
| `rrv_values.json` | FrequentMiler Reasonable Redemption Values — authoritative CPP per loyalty program (Marriott 0.77¢, Chase UR 1.5¢, etc.). Plus card-name → program keyword map. | Manual (updated when FM publishes new RRVs) |
| `bonus_trends.json` | Historical daily snapshots of every card's welcome bonus. Fed by `daily_refresh.py`; consumed by `historical_trends.py` for "at all-time high" detection. | Auto (append-only) |
| `test_users.json` | 10 benchmark personas with expected recommendations. Used by `card-agent test-users` and `validate_against_doc`. | Manual |
| `card_database.json` | Legacy static DB. | Manual (but replaced by live sources) |
| `rag_card_cache.json` | Disk cache of the merged card catalog. Regenerated on first call after a cache wipe (~30s cold). | Auto (cache) |
| `last_refresh.json` | Last successful `daily_refresh` metadata (timestamp, counts, status). | Auto |

---

## Key design decisions

1. **Neuro-symbolic split.** The LLM proposes; symbolic code decides. This
   protects against hallucinated recommendations (e.g. a card the user
   already holds, or one that violates 5/24) — the verifier always has
   the final veto.

2. **EV formula is shared across LLM prompt + Verifier + UI.** The
   formula is:
   ```
   net_ev = signup_bonus_value_usd
          + (min_spend × base_rate × point_value_cpp / 100)   # conservative — only min-spend earning
          + annual_value_usd                                  # free nights, credits, elite benefits
          − (annual_fee if not waived year 1 else 0)
   ```
   All three systems use the same formula so the LLM's predicted EV
   matches the Verifier's computed EV matches what the UI displays.

3. **Point valuations are grounded.** CPP never comes from the LLM. It's
   looked up from FrequentMiler RRVs stored in `rrv_values.json`, with
   per-card overrides in `card_overrides.json` when the program RRV
   doesn't apply. The UI labels show whether a valuation came from RRV,
   from a hand-adjusted override, or from a fallback (and by how much
   the override deviates from the RRV).

4. **Bonus currency is explicit.** Cards carry `signup_bonus_currency`
   ∈ {points, nights, $} so a 3-free-night bonus isn't confused with a
   3-point bonus. Valuation formula differs per currency.

5. **Temporal RAG.** Knowledge chunks have `valid_from` / `valid_to`;
   queries filter by today's date so expired offers are invisible.

6. **Hard rules only filter; soft rules warn.** This is the rule the
   UI + backend both obey. Only 5/24-type violations drop a card from
   the list. Credit-score mismatch, min-spend tightness, Marriott
   cross-family conflicts — all shown with a warning chip but the card
   remains recommendable.

7. **Goal alignment tilts ranking, doesn't filter.** `net_ev` is
   multiplied by 1.3× for goal-match, 0.4× for goal-mismatch — so a
   cashback user sees travel cards lower in the list but can still
   scroll to them.

8. **Business cards are hard-filtered when the user has no business.**
   This is the one case where goal/fit becomes a hard rule, because a
   W-2-only user applying for a business card is worse than a soft miss
   — it's likely an application rejection.

9. **LLM is optional.** `/rank` runs without the LLM (~40ms). `/recommend`
   adds the LLM reasoning (~10s). The UI fires both in parallel and
   merges: EV-ranked list renders instantly, LLM badges appear when
   that call returns.

---

## Runtime knobs

| Env var | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | — | Required for any OpenAI model |
| `ANTHROPIC_API_KEY` | — | Required for any Claude model |
| `OPENAI_MODEL` | `gpt-4o` | Default LLM for `/recommend`. Users can override per-request via the model picker in the UI. Recommended: `gpt-4o` (fast + reliable) or `claude-opus-4-7` (slower, highest quality). |
| `LLM_PROVIDER` | auto-detected | Force `openai` or `anthropic` regardless of model name |

---

## Run it

```bash
# Install
pip install -e .

# Backend
export OPENAI_API_KEY=sk-...
uvicorn api:app --host 127.0.0.1 --port 8000

# Frontend (in sibling ../App/)
cd ../App && npm run dev -- --port 5173

# One-off CLI
card-agent stats              # RAG store summary
card-agent query "CSR bonus"  # semantic search
card-agent refresh            # re-scrape + trend update
card-agent run                # end-to-end pipeline demo
card-agent test-users         # run the 10-persona benchmark
card-agent validate           # cross-check against DoC
```

---

## Testing

| Script | What it tests |
|---|---|
| `card_validator.py` | Every card's schema completeness — no missing required fields, explicit nulls where unknown |
| `validate_against_doc.py` | Agent picks vs. Doctor of Credit's best-offers list |
| `test_users.json` | 10-persona benchmark fixtures (cashback student, travel churner, 5/24-capped, etc.) |
| `card-agent test-users` | Runs each persona through `/recommend` and compares to the `our_recommendation` field |
