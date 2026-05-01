# Local Deployment Guide — card-agent

Time-aware neuro-symbolic credit-card recommendation system. This doc
walks you from a fresh clone to a running app on your machine.

---

## TL;DR

```bash
# 1. Get the code
git clone https://github.com/Jiayihua2001/11_766_Project_Proposal_Template.git
cd 11_766_Project_Proposal_Template

# 2. Set your LLM key (OpenAI or Anthropic — at least one)
export OPENAI_API_KEY=sk-...
# optional:
export ANTHROPIC_API_KEY=sk-ant-...

# 3. Launch both backend + frontend
./run_local.sh
```

Then open **http://localhost:5173** in your browser.

`run_local.sh` starts the FastAPI backend on `:8000` and the Vite dev
server on `:5173` (which proxies `/api/*` → `:8000`). Both support hot
reload. `Ctrl+C` stops both.

**On NERSC Perlmutter** (or any system without a Python in PATH):

```bash
module load python/3.11-24.1.0
export OPENAI_API_KEY=sk-...
./run_local.sh
```

---

## Prerequisites

| Requirement | Tested version | Notes |
|---|---|---|
| Python | **3.11** | 3.10 works too; 3.12 untested |
| Node.js | ≥ 18 | for Vite + React 18 |
| Disk | ~500 MB free | 90 MB sentence-transformers model + ChromaDB + node_modules |
| OpenAI API key | recommended | set `OPENAI_API_KEY`; falls back to a rule-based mock if unset |
| Anthropic API key | optional | set `ANTHROPIC_API_KEY` to enable Claude models in the picker |

---

## Step-by-step (first time)

### 1. Clone + enter

```bash
git clone https://github.com/Jiayihua2001/11_766_Project_Proposal_Template.git
cd 11_766_Project_Proposal_Template
```

### 2. Install the backend

```bash
cd card_agent

# Install with editable mode so the `card-agent` CLI is available
pip install -e .

# One-time: populate the RAG store (scrapes DoC + USCreditCardGuide, ~2 min)
card-agent ingest

# One-time: build historical bonus trends (hits Wayback Machine, ~5 min)
card-agent trends build --quick
```

The one-time commands write to:
- `card_agent/rag_store/` — ChromaDB vector store (~50 MB)
- `card_agent/bonus_trends.json` — historical offer data (~900 KB)

Both are git-tracked so for a fresh clone, these steps can often be
skipped (you'll already have them).

### 3. Install the frontend

```bash
cd ../App
npm install
```

### 4. Configure the LLM

At minimum set one of:

```bash
export OPENAI_API_KEY=sk-proj-...          # required for GPT models
export ANTHROPIC_API_KEY=sk-ant-...         # required for Claude models
```

Optional:

```bash
export OPENAI_MODEL=gpt-5.4-mini            # default if not set
export LLM_PROVIDER=openai                  # force a provider (auto-detected from model name otherwise)
```

Supported models (the picker in the UI lets you switch at runtime):

| Model ID | Provider | Speed | Notes |
|---|---|---|---|
| `gpt-4o` | OpenAI | ~10s | ★ most stable |
| `gpt-4o-mini` | OpenAI | ~13s | cheapest |
| `gpt-5.4` | OpenAI | ~16s | slower, reasoning model |
| `gpt-5.4-mini` | OpenAI | ~8s | **current default** |
| `claude-opus-4-7` | Anthropic | ~15s | highest quality |
| `claude-sonnet-4-6` | Anthropic | ~10s | balanced |
| `claude-haiku-4-5` | Anthropic | ~5s | fastest Claude |

### 5. Run it

```bash
cd ..       # back to repo root
./run_local.sh
```

Or, in two separate terminals:

**Terminal 1 — Backend:**
```bash
cd card_agent
uvicorn api:app --reload --port 8000
```

**Terminal 2 — Frontend:**
```bash
cd App
npm run dev -- --port 5173
```

Open:
- **App:** http://localhost:5173
- **API docs (Swagger):** http://localhost:8000/docs

First page load takes ~10 s while the first `/recommend` call runs the
LLM. Subsequent tab switches are instant (cache survives reloads via
localStorage; see `ARCHITECTURE.md` for the data-flow diagram).

---

## First-run walkthrough

1. The app opens with an **onboarding wizard** (welcome → goal → stage →
   score → income → spend → business → held-cards → done). Go through
   it or skip to use demo defaults.
2. On finish, you land on **Home** with a wallet overview.
3. Click **Next Card** — this is the main screen. You'll see:
   - A loading pulse ("LLM is reasoning…") for ~10 s on first visit.
   - Then 3–5 **LLM Picks** (default view) each with inline rationale.
   - Click **All EV-ranked** to see the top 20 cards strictly by EV.
   - The **Optimal Multi-Card Plan** below shows a 6 or 12-month
     sequence with a Plan Agent narrative explaining why.
4. **Setup** (top nav) re-runs onboarding if you want to update info.
5. **Model picker** (top nav) switches LLM per-request; cache
   invalidates automatically when you change it.

---

## Daily data refresh

The app can call DoC live, but it also maintains:
- `rag_card_cache.json` — merged card catalog (regenerated on cache wipe)
- `bonus_trends.json` — historical bonus snapshots for trend plots
- `last_refresh.json` — metadata for the UI's "data refreshed X ago" chip

Refresh via any of:

```bash
# Manual:
cd card_agent && python3 daily_refresh.py

# Cron (recommended on Linux):
crontab -e
# Then add:
#   0 3 * * * cd /abs/path/to/card_agent && /usr/bin/python3 daily_refresh.py >> /var/log/card-agent-refresh.log 2>&1

# While backend is running:
curl -X POST http://localhost:8000/admin/refresh

# Or from the UI: click the "Data refreshed X ago" chip in the top nav.
```

On Perlmutter (no system cron), use a long-running tmux loop:

```bash
tmux new -s refresh
while true; do python3 daily_refresh.py; sleep 86400; done
# Ctrl-B D to detach
```

---

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | at least one LLM key | GPT models |
| `ANTHROPIC_API_KEY` | at least one LLM key | Claude models |
| `OPENAI_MODEL` | no | Server default model (default: `gpt-5.4-mini`). Can be any whitelist entry; overridden per-request by the UI picker. |
| `LLM_PROVIDER` | no | Force `openai` or `anthropic` regardless of model name |
| `PORT_BACKEND` | no | Backend port (default `8000`) |
| `PORT_FRONTEND` | no | Vite dev server port (default `5173`) |

---

## Persistence

The following need to survive restarts:

| File / dir | Purpose | Size |
|---|---|---|
| `card_agent/rag_store/` | ChromaDB vectors | ~50 MB |
| `card_agent/bonus_trends.json` | Historical bonus data | ~900 KB |
| `card_agent/rag_card_cache.json` | Merged card catalog | ~200 KB |
| `card_agent/last_refresh.json` | Refresh metadata | < 1 KB |

All are tracked in git so a fresh clone has usable defaults. Deleting
`rag_card_cache.json` forces a ~30-second rebuild on next startup;
deleting `rag_store/` requires running `card-agent ingest` again.

---

## Verifying the install

```bash
# Backend health
curl http://localhost:8000/health
# → {"status":"ok","service":"card-agent","version":"0.1.0"}

# Models endpoint — confirms which LLM providers have keys configured
curl http://localhost:8000/models

# Fast EV-only rank (no LLM)
curl -X POST http://localhost:8000/rank \
  -H 'Content-Type: application/json' \
  -d '{"user":{"name":"T","user_type":"working","credit_score":740,"credit_history_years":4,"monthly_spend":{"other":1500},"goal":"travel","has_business":false,"held_cards":[],"previously_held_card_ids":[]},"top_k":5}'

# Full pipeline (with LLM — takes ~10 s)
curl -X POST http://localhost:8000/recommend \
  -H 'Content-Type: application/json' \
  -d '{"user":{"name":"T","user_type":"working","credit_score":740,"credit_history_years":4,"monthly_spend":{"other":1500},"goal":"travel","has_business":false,"held_cards":[],"previously_held_card_ids":[]},"query":"best card now"}'
```

---

## Running tests / validators

```bash
cd card_agent

# Check every card in the DB for schema completeness
card-agent validate

# Run the 10-persona benchmark
card-agent test-users

# Inspect a single card's trend
card-agent trends show "Chase Sapphire Preferred"

# Quick RAG search
card-agent query "best travel card signup bonus"
```

---

## Common issues

| Symptom | Cause / fix |
|---|---|
| Page is blank at `:5173` | Hard reload (Cmd/Ctrl+Shift+R). If still blank, open DevTools Console and look for errors. Most commonly a stale build — delete `App/node_modules/.vite/` and restart. |
| `OPENAI_API_KEY not set` in backend log | Set it before launching, or use the Claude path by setting `ANTHROPIC_API_KEY` + `OPENAI_MODEL=claude-sonnet-4-6`. The app also runs with no key at all (mock planner). |
| `[PlannerAgent] Failed to parse response:` empty | The model returned an unparseable response. Switch the UI model picker to `GPT-4o` (most stable) or `gpt-5.4-mini`. |
| `/recommend` takes 30+ seconds | Cold RAG cache (first call after deleting `rag_card_cache.json`). Normal for the first request; subsequent cache-hit requests are <1s. |
| "LLM Picks (0)" even after loading | The model returned reasoning but no candidates (gpt-5 reasoning models sometimes exhaust their token budget on reasoning alone). Pick a different model. |
| Tab switch re-fires the LLM | Shouldn't happen in current build — hooks are hoisted into DataContext. If it does, hard-reload + check DevTools Network: any `/recommend` call on tab switch is a bug worth reporting. |
| Port already in use | `PORT_BACKEND=8001 PORT_FRONTEND=5174 ./run_local.sh` |
| Wayback Machine timeout during `trends build` | Retry the command; it has retry logic + 2s backoff. |
| `module: command not found` on NERSC | You're likely not on a login node, or the `modules` env isn't loaded. Use `source /etc/profile` or similar. |

---

## Stopping the app

If you used `run_local.sh`: `Ctrl+C` in that terminal (kills both).

If you ran services manually:
```bash
# Backend
ps -ef | grep "uvicorn api:app" | grep -v grep | awk '{print $2}' | xargs -r kill

# Frontend
ps -ef | grep "vite --port 5173" | grep -v grep | awk '{print $2}' | xargs -r kill
```

---

## Project layout

```
11_766_Project_Proposal_Template/
├── card_agent/                (Python backend)
│   ├── api.py                 ← FastAPI entry (`uvicorn api:app`)
│   ├── cli.py                 ← CLI entry (`card-agent`)
│   ├── orchestrator.py        ← pipeline wiring
│   ├── models.py              ← dataclasses
│   ├── state_manager.py       ← WalletSnapshot builder
│   ├── planner_agent.py       ← LLM planner (OpenAI + Anthropic)
│   ├── constraint_verifier.py ← symbolic 5/24, lifetime, family rules
│   ├── simulator.py           ← multi-card decision tree
│   ├── reminder_agent.py      ← deadline + fee alerts
│   ├── rag_pipeline.py        ← ChromaDB RAG
│   ├── rag_card_source.py     ← live card catalog (DoC + overrides + RRV)
│   ├── historical_trends.py   ← bonus_trends.json reader/writer
│   ├── daily_refresh.py       ← cron-able daily update
│   ├── card_overrides.json    ← curated per-card metadata
│   ├── rrv_values.json        ← FrequentMiler RRVs
│   ├── bonus_trends.json      ← historical snapshots (auto-appended)
│   ├── test_users.json        ← 10-persona benchmark
│   ├── pyproject.toml
│   └── ARCHITECTURE.md        ← full system doc
├── App/                       (Vite + React frontend)
│   ├── package.json
│   ├── vite.config.js
│   └── src/
│       ├── main.jsx
│       ├── App.jsx            ← mobile layout
│       ├── WebApp.jsx         ← desktop layout
│       ├── UserContext.jsx
│       ├── DataContext.jsx    ← hoisted fetch layer
│       ├── useRecommendations.js  ← three API hooks + cache
│       ├── Onboarding.jsx
│       ├── ProfileForm.jsx
│       ├── TrendChart.jsx
│       ├── ModelPicker.jsx
│       └── api.js             ← HTTP client
├── run_local.sh               ← one-shot launcher
├── DEPLOYMENT.md              ← this file
├── Dockerfile                 ← prod single-container
├── Dockerfile.backend         ← dev backend-only
└── docker-compose.yml         ← dev both services
```

---

## Advanced: Docker

### Single production container

```bash
docker build -t card-agent .
docker run --rm -p 8000:8000 \
  -e OPENAI_API_KEY=sk-... \
  card-agent
# → open http://localhost:8000
```

FastAPI serves both `/api/*` and the built React bundle at `/`.

### Dev with hot reload (both services)

```bash
export OPENAI_API_KEY=sk-...
docker-compose up --build
```

Backend on `:8000`, frontend on `:5173`, both with hot reload. Use this
when you want Docker isolation but still want edits to rebuild.

---

## What's where in the architecture

For a full walkthrough of the request lifecycle and every module's role,
see [`card_agent/ARCHITECTURE.md`](card_agent/ARCHITECTURE.md).

Short version:

```
User query
   → State Manager (wallet snapshot)
   → RAG pipeline (relevant offers + temporal filter)
   → Card catalog + RRV point valuations
   → Prefilter (drops held/business/hard-rule violators, top-20 by EV)
   → Planner LLM (picks 3–5, generates rationale)
   → Constraint Verifier (re-verifies each pick, computes deterministic net_ev)
   → Simulator (6–12 month decision tree; Plan Agent narrates why)
   → Reminder Agent (deadlines + fees)
   → JSON response to frontend
```
