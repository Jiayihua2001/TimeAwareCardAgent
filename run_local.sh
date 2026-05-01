#!/bin/bash
# run_local.sh — Start card-agent full stack locally (no Docker)
#
# Starts:
#   - FastAPI backend on :8000
#   - Vite dev server on :5173 (proxies /api/* -> :8000)
#
# Prerequisites:
#   - Python 3.10+ with deps from card_agent/requirements.txt
#   - Node.js 18+ with npm
#   - OPENAI_API_KEY (or ANTHROPIC_API_KEY) — optional, falls back to mock planner
#
# On NERSC Perlmutter the script auto-loads python/3.11-24.1.0 if
# the `module` command is available. Otherwise it uses whatever python3
# is on PATH.
#
# Usage:
#   export OPENAI_API_KEY=sk-...
#   ./run_local.sh
#
# Open: http://localhost:5173

set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

PORT_BACKEND=${PORT_BACKEND:-8000}
PORT_FRONTEND=${PORT_FRONTEND:-5173}
DEFAULT_MODEL=${OPENAI_MODEL:-gpt-5.4-mini}

echo "╔══════════════════════════════════════════════════════════════╗"
echo "║   card-agent — starting full stack locally                  ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""

# ── Load NERSC Python module if `module` exists and user hasn't loaded one ──
# Perlmutter's default python3 is 3.6 which doesn't support modern
# fastapi/pydantic. Auto-load the 3.11 module if nothing else is set.
if command -v module &>/dev/null; then
  CURRENT_PY_VER=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || echo "none")
  if [[ "$CURRENT_PY_VER" =~ ^3\.(6|7|8|9)$ ]] || [ "$CURRENT_PY_VER" = "none" ]; then
    echo "→ Loading python/3.11-24.1.0 (current: $CURRENT_PY_VER)"
    module load python/3.11-24.1.0 2>/dev/null || true
    NEW_PY_VER=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || echo "none")
    echo "✓ Python: $NEW_PY_VER ($(which python3))"
  else
    echo "✓ Python $CURRENT_PY_VER already loaded ($(which python3))"
  fi
else
  CURRENT_PY_VER=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || echo "none")
  echo "✓ Using system Python $CURRENT_PY_VER ($(which python3))"
fi

# ── LLM API keys ──────────────────────────────────────────────────────
if [ -z "${OPENAI_API_KEY:-}" ] && [ -z "${ANTHROPIC_API_KEY:-}" ]; then
  echo "⚠  Neither OPENAI_API_KEY nor ANTHROPIC_API_KEY set — /recommend will use mock planner"
  echo "   Export a key before re-running for full LLM recommendations:"
  echo "     export OPENAI_API_KEY=sk-proj-..."
  echo "     export ANTHROPIC_API_KEY=sk-ant-..."
else
  [ -n "${OPENAI_API_KEY:-}" ] && echo "✓ OpenAI API key detected"
  [ -n "${ANTHROPIC_API_KEY:-}" ] && echo "✓ Anthropic API key detected"
fi
echo "✓ OPENAI_MODEL=$DEFAULT_MODEL"

# ── Check backend deps ────────────────────────────────────────────────
echo "→ Checking backend deps..."
MISSING=$(python3 -c "
import sys
required = ['fastapi', 'uvicorn', 'pydantic', 'requests', 'bs4', 'chromadb',
            'sentence_transformers', 'openai', 'anthropic', 'matplotlib', 'numpy']
missing = []
for m in required:
    try:
        __import__(m)
    except ImportError:
        missing.append(m)
print(','.join(missing))
" 2>/dev/null)
if [ -n "$MISSING" ]; then
  echo "✗ Missing Python deps: $MISSING"
  echo "  Install with:"
  echo "    pip install -r card_agent/requirements.txt"
  echo "  Or:"
  echo "    cd card_agent && pip install -e ."
  exit 1
fi
echo "✓ All backend deps present"

# ── Check frontend deps ───────────────────────────────────────────────
if [ ! -d "App/node_modules" ]; then
  echo "→ Installing frontend deps..."
  (cd App && npm install)
fi
echo "✓ Frontend deps present"

# ── Kill any stale uvicorn on this port ──────────────────────────────
if lsof -ti:"$PORT_BACKEND" &>/dev/null; then
  echo "→ Killing stale process on :$PORT_BACKEND"
  lsof -ti:"$PORT_BACKEND" | xargs kill 2>/dev/null || true
  sleep 1
fi

# ── Start backend ─────────────────────────────────────────────────────
echo ""
echo "→ Starting backend on :$PORT_BACKEND..."
(
  cd card_agent
  OPENAI_MODEL="$DEFAULT_MODEL" \
    uvicorn api:app --host 127.0.0.1 --port "$PORT_BACKEND"
) &
BACKEND_PID=$!

# Wait for backend to be ready (up to 90s — cold ChromaDB + embedding load)
echo "  (cold start takes ~30s while ChromaDB + embedding model load)"
DEADLINE=$(( SECONDS + 90 ))
until curl -sf "http://127.0.0.1:$PORT_BACKEND/health" > /dev/null 2>&1; do
  if [ $SECONDS -ge $DEADLINE ]; then
    echo "✗ Backend didn't come up in 90s — check logs above"
    kill "$BACKEND_PID" 2>/dev/null || true
    exit 1
  fi
  sleep 1
done
echo "✓ Backend ready at http://localhost:$PORT_BACKEND"
echo "  API docs: http://localhost:$PORT_BACKEND/docs"

# ── Start frontend ────────────────────────────────────────────────────
echo ""
echo "→ Starting Vite dev server on :$PORT_FRONTEND..."
(cd App && npm run dev -- --port "$PORT_FRONTEND") &
FRONTEND_PID=$!

# Cleanup on exit
cleanup() {
  echo ""
  echo "Shutting down..."
  kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo ""
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║   Open: http://localhost:$PORT_FRONTEND                          ║"
echo "║   Ctrl+C to stop both processes                             ║"
echo "╚══════════════════════════════════════════════════════════════╝"

wait
