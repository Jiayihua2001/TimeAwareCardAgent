"""
api.py — FastAPI backend for card-agent

Wraps the full card_agent pipeline as HTTP endpoints consumed by the
Vite/React frontend.

Run with:
    uvicorn api:app --reload --port 8000

Endpoints:
    GET  /health                    — health check
    GET  /cards                     — list all cards from live RAG
    GET  /cards/{card_id}           — single card details
    GET  /trends/{card_name}        — historical bonus trend for a card
    GET  /trends                    — summary of all card trends
    POST /query                     — RAG semantic search
    POST /recommend                 — full recommendation pipeline
    GET  /plot/{card_name}          — download trend plot PNG
"""

from __future__ import annotations

import os
import sys
from datetime import date
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

# Ensure card_agent modules are importable
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from datetime import date as _date
from models import UserProfile, HeldCard, CardIssuer, UserType, GoalType
from state_manager import StateManagerAgent
from rag_pipeline import build_rag_pipeline
from planner_agent import PlannerAgent
from constraint_verifier import ConstraintVerifier
from rag_card_source import load_card_database, get_card_by_id
from historical_trends import load_trends, find_card_trend
from plot_trends import plot_recommended_cards
from simulator import TimelineSimulator
from reminder_agent import ReminderAgent


# ── App setup ─────────────────────────────────────────────────────────

app = FastAPI(
    title="card-agent API",
    description="Time-aware neuro-symbolic credit card recommendation agent",
    version="0.1.0",
)

# CORS — allow Vite dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Cache expensive resources at module load
_pipeline = None
_planners: dict[str, PlannerAgent] = {}  # keyed by model name

DEFAULT_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")

# Whitelist of user-selectable models. Availability decided at request time
# based on which API keys are present.
AVAILABLE_MODELS = [
    # OpenAI
    {"id": "gpt-4o",         "label": "GPT-4o ★ stable",        "provider": "openai"},
    {"id": "gpt-4o-mini",    "label": "GPT-4o mini",            "provider": "openai"},
    {"id": "gpt-5.4",        "label": "GPT-5.4",                "provider": "openai"},
    {"id": "gpt-5.4-mini",   "label": "GPT-5.4 mini",           "provider": "openai"},
    # Anthropic
    {"id": "claude-opus-4-7",    "label": "Claude Opus 4.7",    "provider": "anthropic"},
    {"id": "claude-sonnet-4-6",  "label": "Claude Sonnet 4.6",  "provider": "anthropic"},
    {"id": "claude-haiku-4-5",   "label": "Claude Haiku 4.5",   "provider": "anthropic"},
]


def get_pipeline():
    global _pipeline
    if _pipeline is None:
        _pipeline = build_rag_pipeline(verbose=False)
    return _pipeline


def get_planner(model: str | None = None):
    """Return a cached PlannerAgent for the requested model (or default)."""
    m = (model or DEFAULT_MODEL).strip()
    if m not in _planners:
        # Pick the key matching the detected provider
        provider = PlannerAgent._detect_provider(m)
        key_env = "ANTHROPIC_API_KEY" if provider == "anthropic" else "OPENAI_API_KEY"
        api_key = os.environ.get(key_env, "") or None
        _planners[m] = PlannerAgent(api_key=api_key, model=m)
    return _planners[m]


# ── Pydantic models ──────────────────────────────────────────────────

class HeldCardIn(BaseModel):
    card_id: str
    card_name: str
    issuer: str
    opened_date: str        # ISO "YYYY-MM-DD"
    annual_fee: float = 0.0
    bonus_earned: bool = True
    is_active: bool = True


class UserProfileIn(BaseModel):
    name: str = "User"
    user_type: str = "working"           # student / working / established
    credit_score: int = 720
    credit_history_years: float = 3.0
    monthly_spend: dict[str, float]      # {"dining": 300, ...}
    goal: str = "both"                   # travel / cashback / both
    has_business: bool = False           # True if user has a sole-prop / side gig / registered biz
    max_annual_fee_pref: Optional[float] = None  # hard filter on annual_fee; None = no cap
    travel_frequency: Optional[str] = None       # "rarely" / "occasional" / "frequent"
    held_cards: list[HeldCardIn] = []
    previously_held_card_ids: list[str] = []


class RecommendRequest(BaseModel):
    user: UserProfileIn
    query: str = "What is the best credit card to apply for right now?"
    model: Optional[str] = None         # overrides server default; validated against AVAILABLE_MODELS
    include_simulation: bool = False    # multi-card decision tree — expensive, off by default
    include_plot: bool = False           # matplotlib trend PNG — also expensive


class QueryRequest(BaseModel):
    query: str
    top_k: int = 5
    check_date: Optional[str] = None


# ── Helper: convert Pydantic input → internal UserProfile ────────────

_USER_TYPE_MAP = {
    "student": UserType.STUDENT,
    "working": UserType.WORKING,
    "established": UserType.ESTABLISHED,
}
_GOAL_MAP = {
    "travel": GoalType.TRAVEL,
    "cashback": GoalType.CASHBACK,
    "both": GoalType.BOTH,
}
_ISSUER_MAP = {v.value.lower(): v for v in CardIssuer}


def _to_user_profile(u: UserProfileIn) -> UserProfile:
    held = []
    for h in u.held_cards:
        held.append(HeldCard(
            card_id=h.card_id,
            card_name=h.card_name,
            issuer=_ISSUER_MAP.get(h.issuer.lower(), CardIssuer.CHASE),
            opened_date=_date.fromisoformat(h.opened_date),
            annual_fee=h.annual_fee,
            bonus_earned=h.bonus_earned,
            is_active=h.is_active,
        ))
    return UserProfile(
        name=u.name,
        user_type=_USER_TYPE_MAP.get(u.user_type, UserType.WORKING),
        credit_score=u.credit_score,
        credit_history_years=u.credit_history_years,
        monthly_spend=u.monthly_spend,
        goal=_GOAL_MAP.get(u.goal, GoalType.BOTH),
        held_cards=held,
        previously_held_card_ids=u.previously_held_card_ids,
        has_business=u.has_business,
        max_annual_fee_pref=u.max_annual_fee_pref,
        travel_frequency=u.travel_frequency,
    )


# ── Endpoints ─────────────────────────────────────────────────────────

@app.get("/health")
def health():
    """Health check."""
    return {"status": "ok", "service": "card-agent", "version": "0.1.0"}


@app.get("/models")
def models():
    """
    List user-selectable LLM models plus which providers have credentials
    configured server-side. Frontend uses this to populate the model picker
    and grey out unavailable models.
    """
    openai_ok = bool(os.environ.get("OPENAI_API_KEY"))
    anthropic_ok = bool(os.environ.get("ANTHROPIC_API_KEY"))
    out = []
    for m in AVAILABLE_MODELS:
        available = (
            (m["provider"] == "openai" and openai_ok)
            or (m["provider"] == "anthropic" and anthropic_ok)
        )
        out.append({**m, "available": available})
    return {
        "default": DEFAULT_MODEL,
        "providers": {"openai": openai_ok, "anthropic": anthropic_ok},
        "models": out,
    }


@app.get("/validated")
def validated_catalog():
    """
    Full validated card catalog.
    Every card in a normalized schema; unknown fields returned as null
    (not defaulted). Includes a _validation block per card showing what
    is known vs unknown, plus a top-level summary.
    """
    from card_validator import validate_all
    entries, summary = validate_all()
    return {"cards": entries, "summary": summary}


@app.get("/validated/{card_id}")
def validated_card(card_id: str):
    """Validated record for a single card."""
    from card_validator import validate_all
    entries, _ = validate_all()
    for e in entries:
        if e["card_id"] == card_id:
            return e
    raise HTTPException(status_code=404, detail=f"Card '{card_id}' not found")


@app.get("/status")
def status():
    """
    Backend + data-freshness status.
    Reads last_refresh.json produced by daily_refresh.py.
    """
    from daily_refresh import read_status
    refresh = read_status()
    cards = load_card_database()
    trends = load_trends()
    return {
        "backend_version": "0.1.0",
        "num_cards": len(cards),
        "num_trends_tracked": len(trends),
        "last_refresh": refresh,  # None if never refreshed
    }


@app.post("/admin/refresh")
def admin_refresh():
    """
    Trigger a daily refresh manually. Runs synchronously (~30s to scrape DoC + update trends).
    Returns the status payload.
    """
    from daily_refresh import run_refresh
    result = run_refresh(verbose=False)
    return result


@app.get("/cards")
def list_cards():
    """List all cards available in the live RAG."""
    cards = load_card_database()
    return [
        {
            "card_id": c.card_id,
            "name": c.name,
            "issuer": c.issuer.value,
            "annual_fee": c.annual_fee,
            "signup_bonus_points": c.signup_bonus_points,
            "signup_bonus_value_usd": c.signup_bonus_value_usd,
            "signup_bonus_currency": c.signup_bonus_currency,
            "min_spend": c.min_spend,
            "min_spend_months": c.min_spend_months,
            "tags": c.tags,
        }
        for c in cards
    ]


class RankRequest(BaseModel):
    user: UserProfileIn
    top_k: int = 10
    include_invalid: bool = False


def _classify_card_type(card, cpp_source: str) -> str:
    """Classify a card as 'cashback', 'travel', or 'both' for goal alignment.

    Uses the CPP source (authoritative: we already know which program it
    redeems into) plus fall-backs on name and signup currency.
    """
    # Cashback: explicit RRV cashback lookup, $ bonus, or cpp < 1.1 and no
    # category_multipliers pointing at travel/hotel/airline
    if cpp_source == "rrv:cashback":
        return "cashback"
    if card.signup_bonus_currency == "$":
        return "cashback"
    # All other RRV programs (transferable UR/MR/TY, hotel, airline) are travel
    if cpp_source.startswith("rrv:"):
        return "travel"
    # Fallback: name-based sniff
    name_l = card.name.lower()
    if any(k in name_l for k in ("cash", "cashback", "double cash", "active cash", "quicksilver", "custom cash", "freedom unlimited", "freedom flex")):
        return "cashback"
    return "both"


def _goal_alignment_factor(card_type: str, user_goal: str) -> float:
    """Multiplier applied to net_ev before sorting.

    - Matched goal → 1.3× (surface it)
    - Mismatched goal → 0.4× (push hard but don't hide)
    - Neutral card / 'both' goal → 1.0×

    The mismatch penalty is intentionally strong (0.4×) because travel
    bonuses ($1500+) otherwise dwarf cashback ($200–600) and push all
    cashback cards out of the top 5 even for users who explicitly said
    they want cashback.
    """
    if user_goal == "both" or card_type == "both":
        return 1.0
    if user_goal == card_type:
        return 1.3
    return 0.4


def _is_business_card(card) -> bool:
    """Detect a business card from tags, card_id, or name.

    Some scraped cards don't carry the 'business' tag and their card_id
    doesn't end with '_business', but the name contains 'Business'. Cover
    all three paths.
    """
    if "business" in card.tags:
        return True
    if "_business" in card.card_id or card.card_id.endswith("_business"):
        return True
    name_l = (card.name or "").lower()
    # Business variants consistently include the word 'business' in their name
    return " business" in name_l or name_l.startswith("business ") or "business " in name_l


@app.post("/rank")
def rank_cards(req: RankRequest):
    """
    Rank ALL cards by net first-year EV for the given user.
    Fast path that skips the LLM; uses verifier + RAG card data directly.
    Returns top_k cards (default 10), filtered to constraint-valid ones.
    """
    user = _to_user_profile(req.user)
    state = StateManagerAgent(user)
    snapshot = state.get_snapshot(_date.today())
    verifier = ConstraintVerifier(snapshot)

    cards = load_card_database()
    trends = load_trends()
    user_goal = req.user.goal  # "travel" | "cashback" | "both"

    has_business = bool(getattr(req.user, "has_business", False))
    max_fee = getattr(req.user, "max_annual_fee_pref", None)
    scored = []
    filtered_out = []  # cards dropped with reasons — exposed for the "Why not?" panel
    for card in cards:
        # Skip cards the user already holds (duplicate bonus eligibility)
        if any(h.card_id == card.card_id for h in user.held_cards):
            filtered_out.append({"card_id": card.card_id, "card_name": card.name, "reason": "already_held"})
            continue
        # HARD filter: business cards when user doesn't have a business.
        if _is_business_card(card) and not has_business:
            filtered_out.append({
                "card_id": card.card_id, "card_name": card.name,
                "reason": "business_card_no_business",
                "detail": "Business card but user didn't indicate a business (sole prop / side gig / LLC).",
            })
            continue
        # HARD filter: annual fee exceeds the user's stated max preference.
        # Waived-year-1 cards still count toward year-2+, so we treat the
        # full fee as the threshold test.
        if max_fee is not None and (card.annual_fee or 0) > max_fee:
            filtered_out.append({
                "card_id": card.card_id, "card_name": card.name,
                "reason": "over_fee_budget",
                "detail": f"${card.annual_fee:.0f}/yr exceeds user's ${max_fee:.0f} max.",
            })
            continue
        result = verifier.verify_single_card(card.card_id)
        if not result.is_valid and not req.include_invalid:
            filtered_out.append({
                "card_id": card.card_id, "card_name": card.name,
                "reason": "constraint_violation",
                "detail": "; ".join(v.rule_name for v in result.violations)[:120] or "invalid",
            })
            continue

        trend = find_card_trend(card.name, trends)
        trend_dict = None
        if trend and len(trend.data_points) >= 2:
            trend_dict = {
                "current": trend.current_bonus,
                "all_time_high": trend.all_time_high,
                "average": trend.average_bonus,
                "is_at_high": trend.is_at_high,
                "observations": len(trend.data_points),
            }

        # EV breakdown — minimum-spend earning only (conservative, guaranteed)
        bonus_value = card.signup_bonus_value_usd
        fee = 0 if card.annual_fee_waived_year1 else card.annual_fee
        # Earnings on just the min_spend required to unlock the bonus, at base rate.
        # Matches CreditCard.net_first_year_value so breakdown sums to net_ev.
        earning = card.min_spend * card.base_rate * (card.point_value_cpp / 100)
        has_multipliers = bool(card.category_multipliers)

        # Extract CPP source from tags (e.g. "cpp:card_family:hilton")
        cpp_source = "unknown"
        for t in card.tags:
            if t.startswith("cpp:"):
                cpp_source = t[4:]
                break

        # Goal alignment — tilt ranking toward the user's stated goal.
        # Business cards are already hard-filtered above when user has no
        # business, so business_factor is just 1.0 here.
        card_type = _classify_card_type(card, cpp_source)
        goal_factor = _goal_alignment_factor(card_type, user_goal)
        business_factor = 1.0
        adjusted_ev = result.net_ev * goal_factor * business_factor

        scored.append({
            "card_id": card.card_id,
            "card_name": card.name,
            "issuer": card.issuer.value,
            "annual_fee": card.annual_fee,
            "annual_fee_waived_year1": card.annual_fee_waived_year1,
            "signup_bonus_points": card.signup_bonus_points,
            "signup_bonus_value_usd": card.signup_bonus_value_usd,
            "signup_bonus_currency": card.signup_bonus_currency,
            "min_spend": card.min_spend,
            "min_spend_months": card.min_spend_months,
            "net_ev": result.net_ev,
            "adjusted_ev": round(adjusted_ev, 2),      # net_ev × goal tilt × business demotion
            "card_type": card_type,                     # "travel" | "cashback" | "both"
            "goal_fit": "match" if (card_type == user_goal or user_goal == "both" or card_type == "both")
                         else "mismatch",
            "ev_breakdown": {
                "bonus_value": round(bonus_value, 2),
                "year1_earning": round(earning, 2),
                "annual_value_usd": round(card.annual_value_usd, 2),
                "annual_fee": round(fee, 2),
                "point_value_cpp": card.point_value_cpp,
                "cpp_source": cpp_source,
                "has_category_multipliers": has_multipliers,
                "data_quality": "curated" if "curated" in card.tags else "estimated",
                "goal_factor": goal_factor,
                "business_factor": business_factor,
            },
            "category_multipliers": card.category_multipliers,
            "is_valid": result.is_valid,
            "violations": [{"rule_name": v.rule_name, "message": v.message} for v in result.violations],
            "warnings": [{"rule_name": w.rule_name, "message": w.message} for w in result.warnings],
            "tags": card.tags,
            "trend": trend_dict,
        })

    # Sort by adjusted_ev so goal tilt + business demotion actually affect display order.
    scored.sort(key=lambda c: c["adjusted_ev"], reverse=True)
    return {
        "total_evaluated": len(scored),
        "top": scored[:req.top_k],
        "filtered_out": filtered_out,   # held cards, invalid cards — for "Why not?" panel
    }


@app.get("/cards/{card_id}")
def get_card(card_id: str):
    """Get details for a single card, including curated notes if available."""
    card = get_card_by_id(card_id)
    if not card:
        raise HTTPException(status_code=404, detail=f"Card '{card_id}' not found")

    # Look up curated notes for this card
    from rag_card_source import _load_overrides
    notes = None
    for entry in _load_overrides():
        if entry.get("card_id") == card.card_id:
            notes = entry.get("notes")
            break

    return {
        "card_id": card.card_id,
        "name": card.name,
        "issuer": card.issuer.value,
        "annual_fee": card.annual_fee,
        "annual_fee_waived_year1": card.annual_fee_waived_year1,
        "signup_bonus_points": card.signup_bonus_points,
        "signup_bonus_value_usd": card.signup_bonus_value_usd,
        "signup_bonus_currency": card.signup_bonus_currency,
        "min_spend": card.min_spend,
        "min_spend_months": card.min_spend_months,
        "category_multipliers": card.category_multipliers,
        "base_rate": card.base_rate,
        "point_value_cpp": card.point_value_cpp,
        "counts_toward_524": card.counts_toward_524,
        "has_lifetime_language": card.has_lifetime_language,
        "credit_score_min": card.credit_score_min,
        "tags": card.tags,
        "notes": notes,
    }


@app.get("/trends")
def trends_summary():
    """Summary of all card trends."""
    trends = load_trends()
    out = []
    for trend in trends.values():
        if len(trend.data_points) < 2:
            continue
        out.append({
            "card_name": trend.card_name,
            "card_ids": trend.card_ids,
            "current_bonus": trend.current_bonus,
            "all_time_high": trend.all_time_high,
            "all_time_low": trend.all_time_low,
            "average_bonus": trend.average_bonus,
            "is_at_high": trend.is_at_high,
            "observations": len(trend.data_points),
        })
    # Sort by observation count descending
    out.sort(key=lambda x: x["observations"], reverse=True)
    return out


def _compute_bonus_value_usd(card_name: str, bonus_points: int, bonus_currency: str) -> float:
    """Estimate USD value of a bonus observation.

    Lets the frontend plot a comparable Y-axis across points/miles/nights
    instead of raw counts (which don't make sense across currencies —
    "5 nights" is not 4 orders of magnitude smaller than "50,000 points").
    Reuses rag_card_source's RRV lookup + night-cap logic.
    """
    try:
        from rag_card_source import _estimate_point_value_cpp, _estimate_night_value_usd
        from models import CardIssuer
        if not bonus_points:
            return 0.0
        if bonus_currency == "$":
            return float(bonus_points)
        if bonus_currency == "nights":
            usd, _ = _estimate_night_value_usd(bonus_points, card_name)
            return float(usd)
        # points / miles — look up the program's CPP
        cpp, _ = _estimate_point_value_cpp(card_name, CardIssuer.DISCOVER, bonus_currency or "points")
        return bonus_points * cpp / 100.0
    except Exception:
        return 0.0


@app.get("/trends/{card_name}")
def get_trend(card_name: str):
    """Historical bonus trend with per-point USD value + current live offer appended."""
    trends = load_trends()
    trend = find_card_trend(card_name, trends)
    if not trend:
        raise HTTPException(status_code=404, detail=f"No trend for '{card_name}'")

    # Enrich each historical data point with bonus_value_usd.
    points_enriched = []
    for dp in trend.data_points:
        usd = _compute_bonus_value_usd(trend.card_name, dp.bonus_points or 0, dp.bonus_currency or "points")
        points_enriched.append({
            "date": dp.date,
            "bonus_points": dp.bonus_points,
            "bonus_currency": dp.bonus_currency,
            "bonus_value_usd": round(usd, 2),
            "annual_fee": dp.annual_fee,
            "min_spend": dp.min_spend,
            "min_spend_months": dp.min_spend_months,
            "section": dp.section,
            "rank": dp.rank,
        })

    # Append the CURRENT live offer as today's data point if it differs
    # from the last historical entry. The trend file is only updated by
    # daily_refresh — without this, a just-launched offer wouldn't show
    # on the chart until the next cron tick.
    try:
        live_card = None
        # Primary lookup: trend.card_ids (may be empty in older bonus_trends entries)
        for cid in (trend.card_ids or []):
            live_card = get_card_by_id(cid)
            if live_card and live_card.signup_bonus_points:
                break
        # Fallback: name-match against the live card catalog
        if not live_card or not live_card.signup_bonus_points:
            from rag_card_source import load_card_database
            trend_name_l = (trend.card_name or "").lower()
            for c in load_card_database():
                if c.name.lower() == trend_name_l or trend_name_l in c.name.lower() or c.name.lower() in trend_name_l:
                    if c.signup_bonus_points:
                        live_card = c
                        break
        if live_card and live_card.signup_bonus_points:
            last = points_enriched[-1] if points_enriched else None
            live_pts = live_card.signup_bonus_points
            live_cur = live_card.signup_bonus_currency or "points"
            # Only append if the live offer differs from the most recent observation
            if not last or last["bonus_points"] != live_pts or last["bonus_currency"] != live_cur:
                from datetime import date as _dt
                today = _dt.today().isoformat()[:7]  # YYYY-MM (match existing granularity)
                points_enriched.append({
                    "date": today,
                    "bonus_points": live_pts,
                    "bonus_currency": live_cur,
                    "bonus_value_usd": round(float(live_card.signup_bonus_value_usd or 0), 2),
                    "annual_fee": live_card.annual_fee,
                    "min_spend": live_card.min_spend,
                    "min_spend_months": live_card.min_spend_months,
                    "section": "current",
                    "rank": 0,
                    "source": "live",
                })
    except Exception as e:
        pass  # Fall back to trend-only data if live lookup fails

    # Summary stats over the USD-normalized values (comparable across currencies).
    usd_values = [p["bonus_value_usd"] for p in points_enriched if p["bonus_value_usd"] > 0]
    return {
        "card_name": trend.card_name,
        "card_ids": trend.card_ids,
        "current_bonus": points_enriched[-1]["bonus_points"] if points_enriched else trend.current_bonus,
        "current_bonus_currency": points_enriched[-1]["bonus_currency"] if points_enriched else "points",
        "current_bonus_usd": points_enriched[-1]["bonus_value_usd"] if points_enriched else 0,
        "all_time_high": trend.all_time_high,
        "all_time_high_usd": max(usd_values) if usd_values else 0,
        "all_time_low": trend.all_time_low,
        "all_time_low_usd": min(usd_values) if usd_values else 0,
        "average_bonus": trend.average_bonus,
        "average_bonus_usd": round(sum(usd_values) / len(usd_values), 2) if usd_values else 0,
        "is_at_high": trend.is_at_high,
        "data_points": points_enriched,
    }


@app.post("/query")
def query_rag(req: QueryRequest):
    """Semantic search over the RAG store."""
    pipeline = get_pipeline()
    check_date = _date.fromisoformat(req.check_date) if req.check_date else None
    results = pipeline.query(req.query, check_date=check_date, top_k=req.top_k)
    return [
        {
            "chunk_id": c.chunk_id,
            "source": c.source,
            "content": c.content,
            "score": float(s),
            "valid_from": c.valid_from.isoformat(),
            "valid_to": c.valid_to.isoformat() if c.valid_to else None,
            "card_ids": c.card_ids,
            "tags": c.tags,
        }
        for c, s in results
    ]


@app.post("/recommend")
def recommend(req: RecommendRequest):
    """
    Full recommendation pipeline:
      1. Build wallet snapshot from user profile
      2. RAG retrieval + trend context injection
      3. GPT-4o-mini planner generates candidates
      4. Constraint verifier validates & ranks
      5. Timeline simulator builds decision tree
      6. Reminder agent surfaces deadlines
    """
    user = _to_user_profile(req.user)
    pipeline = get_pipeline()

    # Resolve + validate requested model. Only enforce the whitelist when the
    # caller explicitly picked a model; the server's DEFAULT_MODEL env var is
    # always trusted so an operator can run any model name without patching code.
    allowed = {m["id"] for m in AVAILABLE_MODELS}
    if req.model is not None:
        if req.model not in allowed:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown model '{req.model}'. Available: {sorted(allowed)}",
            )
        model_id = req.model
    else:
        model_id = DEFAULT_MODEL.strip()
    planner = get_planner(model_id)
    # Reject if no key for the model's provider
    if not planner.api_key:
        raise HTTPException(
            status_code=400,
            detail=f"No API key set for provider '{planner.provider}'. "
                   f"Set {'ANTHROPIC_API_KEY' if planner.provider == 'anthropic' else 'OPENAI_API_KEY'}.",
        )

    state = StateManagerAgent(user)
    ref_date = _date.today()
    snapshot = state.get_snapshot(ref_date)

    # Pre-rank all cards symbolically and only send the top-N to the LLM.
    # Before: dumped all 94 cards + RAG chunks → ~7K input tokens → 15–20s.
    # After: top 20 constraint-valid candidates, no raw RAG → ~2K tokens → <8s.
    cards = load_card_database()
    trends = load_trends()
    verifier = ConstraintVerifier(snapshot)
    prefiltered = []
    user_goal = req.user.goal
    user_has_business = bool(getattr(req.user, "has_business", False))
    user_max_fee = getattr(req.user, "max_annual_fee_pref", None)
    for c in cards:
        if any(h.card_id == c.card_id for h in user.held_cards):
            continue
        # Hard filter business cards when user has no business
        if _is_business_card(c) and not user_has_business:
            continue
        # Hard filter cards above the user's fee tolerance
        if user_max_fee is not None and (c.annual_fee or 0) > user_max_fee:
            continue
        result = verifier.verify_single_card(c.card_id)
        if not result.is_valid:
            continue
        # Goal-tilt EV for prefilter ordering (same factor as /rank)
        cpp_source = next((t[4:] for t in c.tags if t.startswith("cpp:")), "unknown")
        ct = _classify_card_type(c, cpp_source)
        gf = _goal_alignment_factor(ct, user_goal)
        prefiltered.append((result.net_ev * gf, c))
    prefiltered.sort(key=lambda x: x[0], reverse=True)
    shortlist = prefiltered[:20]  # (adjusted_ev, card) tuples — keep the EV

    # Compact catalog WITH symbolic EV baked in. The EV rank + net_ev + bonus
    # math come from the Constraint Verifier, so the LLM doesn't have to
    # compute them (it tends to get them wrong) — it just has to choose among
    # pre-scored options and explain fit. Ordering is by adjusted EV already.
    catalog = (
        "\n\n## Candidate card pool — top 20, constraint-valid, already "
        "scored by the symbolic Constraint Verifier.\n"
        "Each line shows: EV rank · net_ev (guaranteed first-year value) · "
        "bonus math · fee · min-spend · trend verdict.\n"
        "USE these EV values in your rationale — do not recompute.\n\n"
    )
    for rank_i, (adj_ev, c) in enumerate(shortlist, start=1):
        t = find_card_trend(c.name, trends)
        trend_note = ""
        if t and len(t.data_points) >= 2:
            if t.is_at_high:
                trend_note = " · ★ ALL-TIME HIGH (strong buy)"
            elif t.current_bonus and t.average_bonus and t.current_bonus < t.average_bonus * 0.9:
                trend_note = " · below-avg bonus (consider waiting)"
        # Bonus math line: show the unit clearly (points vs nights vs cash)
        if c.signup_bonus_currency == "nights":
            bonus_math = f"{c.signup_bonus_points} free nights ≈ ${c.signup_bonus_value_usd:,.0f}"
        elif c.signup_bonus_currency == "$":
            bonus_math = f"${c.signup_bonus_value_usd:,.0f} cash"
        else:
            bonus_math = (f"{c.signup_bonus_points:,} pts × {c.point_value_cpp:.2f}¢ = "
                          f"${c.signup_bonus_value_usd:,.0f}")
        catalog += (
            f'#{rank_i:<2}  card_id="{c.card_id}" → {c.name}\n'
            f'      net_ev=${adj_ev:,.0f} · bonus: {bonus_math} · fee: ${c.annual_fee:.0f}'
            f' · min_spend: ${c.min_spend:,.0f}/{c.min_spend_months}mo{trend_note}\n'
        )

    full_context = catalog

    # Plan + verify
    candidates = planner.generate_candidates(
        snapshot=snapshot, available_offers=full_context, user_query=req.query,
    )
    # Diagnostic: track WHY candidates might be empty so the UI can explain.
    # Common causes: model returned empty/unparseable JSON, no API key set,
    # rate limit, network. Without this the LLM-Picks view looks "broken"
    # to the user with no explanation.
    planner_status = "ok"
    if not candidates:
        if not planner.api_key:
            planner_status = "no_api_key"
        else:
            planner_status = "parse_failed"
    # verifier already built above during prefilter — reuse it

    all_results = []
    valid_cards = []
    for seq in candidates:
        app_obj = seq[0]
        result = verifier.verify_single_card(app_obj.card_id)
        card_obj = get_card_by_id(app_obj.card_id)
        trend_obj = find_card_trend(card_obj.name, trends) if card_obj else None

        all_results.append({
            "card_id": app_obj.card_id,
            "card_name": card_obj.name if card_obj else app_obj.card_id,
            "rationale": app_obj.rationale,
            "is_valid": result.is_valid,
            "net_ev": result.net_ev,
            "violations": [
                {"rule": v.rule_name, "message": v.message, "severity": v.severity}
                for v in result.violations
            ],
            "warnings": [
                {"rule": w.rule_name, "message": w.message}
                for w in result.warnings
            ],
            "trend": {
                "current": trend_obj.current_bonus if trend_obj else None,
                "all_time_high": trend_obj.all_time_high if trend_obj else None,
                "average": trend_obj.average_bonus if trend_obj else None,
                "is_at_high": trend_obj.is_at_high if trend_obj else None,
                "observations": len(trend_obj.data_points) if trend_obj else 0,
            } if trend_obj else None,
        })

        if result.is_valid and card_obj:
            valid_cards.append((card_obj, result, app_obj))

    valid_cards.sort(key=lambda x: x[1].net_ev, reverse=True)
    best = valid_cards[0] if valid_cards else None

    # Reminders (fast)
    reminder_agent = ReminderAgent(user, ref_date=ref_date)
    reminders = reminder_agent.generate_reminders()

    # Simulator — only if explicitly requested (expensive: 2-5s)
    simulation = None
    if req.include_simulation:
        simulator = TimelineSimulator(user, ref_date=ref_date)
        simulation = simulator.simulate(horizon_months=6, max_apps=3, top_k_per_step=3).to_dict()

    # Plot — only if explicitly requested (expensive: 1-3s)
    plot_path = None
    if req.include_plot and valid_cards:
        top_names = [c.name for c, _, _ in valid_cards[:5]]
        try:
            plot_path = plot_recommended_cards(
                top_names,
                output_path=os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                          "trend_plots.png"),
                title="Top Recommended Cards — Bonus Trends",
            )
        except Exception:
            plot_path = None

    return {
        "best_card": {
            "card_id": best[0].card_id,
            "card_name": best[0].name,
            "rationale": best[2].rationale,
            "net_ev": best[1].net_ev,
            "annual_fee": best[0].annual_fee,
            "signup_bonus_points": best[0].signup_bonus_points,
            "min_spend": best[0].min_spend,
            "min_spend_months": best[0].min_spend_months,
        } if best else None,
        "all_candidates": all_results,
        "planner_status": planner_status,  # "ok" | "parse_failed" | "no_api_key"
        "model_used": model_id,
        "wallet_snapshot": {
            "chase_524_status": snapshot.chase_524_status,
            "cards_opened_last_24_months": snapshot.cards_opened_last_24_months,
            "active_bonus_chases": snapshot.active_bonus_chases,
            "upcoming_annual_fees": snapshot.upcoming_annual_fees,
            "total_monthly_spend": user.total_monthly_spend,
        },
        "simulation": simulation,    # None unless include_simulation=True
        "reminders": [r.to_dict() for r in reminders],
        "trend_plot_url": "/plot/latest" if plot_path else None,
    }


class SimulateRequest(BaseModel):
    user: UserProfileIn
    horizon_months: int = 6
    max_apps: int = 3
    top_k_per_step: int = 3
    # When set, the simulator pins this card as the m+0 choice and
    # recommends what to open AFTER it over the remaining horizon.
    # Used by the "click a card to see what's next" flow in the UI.
    force_first_card_id: Optional[str] = None


@app.post("/simulate")
def simulate(req: SimulateRequest):
    """
    Dedicated simulation endpoint — builds the multi-card decision tree +
    optimal path. Expensive; call only when user navigates to a screen
    that needs the full tree (Next Card's "Multi-Card Plan").
    """
    user = _to_user_profile(req.user)
    ref_date = _date.today()
    simulator = TimelineSimulator(user, ref_date=ref_date)
    simulation = simulator.simulate(
        horizon_months=req.horizon_months,
        max_apps=req.max_apps,
        top_k_per_step=req.top_k_per_step,
        force_first_card_id=req.force_first_card_id,
    )
    out = simulation.to_dict()

    # Plan Agent — narrate WHY the sequence is optimal. Full user profile
    # (goal, 5/24, held cards, has_business, spend breakdown, etc.) lives
    # in the snapshot, which we pass to the LLM for grounded reasoning.
    try:
        state = StateManagerAgent(user)
        snap = state.get_snapshot(ref_date)
        planner = get_planner(DEFAULT_MODEL)
        out["plan_reasoning"] = planner.generate_plan_reasoning(snap, out.get("optimal_path") or [])
    except Exception as e:
        out["plan_reasoning"] = f"Plan reasoning unavailable: {e}"

    return out


@app.get("/plot/{filename}")
def get_plot(filename: str):
    """Serve generated trend plot PNGs."""
    # Sanitize filename — only allow latest or numeric
    if filename == "latest":
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trend_plots.png")
    else:
        safe = "".join(c for c in filename if c.isalnum() or c in "._-")
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), safe)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Plot not found")
    return FileResponse(path, media_type="image/png")


@app.get("/users/demo")
def demo_users():
    """Return the benchmark test users."""
    import json
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_users.json")
    if not os.path.exists(path):
        return {"users": []}
    with open(path) as f:
        return json.load(f)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
