#!/usr/bin/env python3
"""
card_validator.py — Card data validation + schema enrichment

Acts as a "card validator agent":
  1. Loads the live card catalog (RAG + curated overrides)
  2. Dedupes cards (same card_id = duplicate — keep highest EV offer)
  3. Emits each card in a normalized schema the UI can consume directly
  4. Honest about gaps: marks unknown fields as None rather than defaulting to 0
  5. Attaches a per-card validation report (which fields are known/unknown)

Usage:
    # CLI
    python card_validator.py                 # validate + print summary
    python card_validator.py --json > out.json  # emit full catalog as JSON
    python card_validator.py --card amex_gold   # inspect one card

    # From backend
    from card_validator import validate_all
    entries = validate_all()
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date
from collections import Counter

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

from rag_card_source import load_card_database, _load_overrides


# ── Schema fields ─────────────────────────────────────────────────────
# Fields required by the user's schema. Any field not present in the
# scrape or overrides is returned as null (not defaulted to 0).

SCHEMA_FIELDS = [
    # Identity
    "card_id", "card_name", "issuer", "card_type", "official_url",
    # Welcome offer
    "bonus_amount", "bonus_currency", "min_spend_usd", "min_spend_months",
    "bonus_valid_to",
    # Fees
    "annual_fee", "foreign_transaction_fee_pct",
    # APR
    "purchase_apr_range", "intro_apr", "intro_apr_months",
    "balance_transfer_apr_range", "cash_advance_apr", "penalty_apr",
    # Rewards
    "earning_rates",
    # Approval
    "min_credit_score", "requires_ssn", "counts_toward_5_24",
    # Freshness
    "last_updated",
]

# Fields that don't count against "completeness" when null:
# - bonus_valid_to: we RAG daily, fresh data is the source of truth
# - intro_apr: null often means "card has no intro APR" (legitimately)
# - intro_apr_months: same rationale
# - balance_transfer_apr_range: many premium/charge cards don't offer BT
OPTIONAL_FIELDS = {"bonus_valid_to", "intro_apr", "intro_apr_months", "balance_transfer_apr_range"}

# Which fields are considered "critical" — presence is what a validator cares about
CRITICAL_FIELDS = [
    "card_id", "card_name", "issuer", "annual_fee",
    "bonus_amount", "min_spend_usd", "min_spend_months",
    "earning_rates",
]


# ── Helpers ──────────────────────────────────────────────────────────

def _override_for(card_id: str) -> dict | None:
    """Find the override entry for a given card_id."""
    for entry in _load_overrides():
        if entry.get("card_id") == card_id:
            return entry
    return None


def _infer_bonus_currency(card) -> str | None:
    """Infer bonus currency label from card type."""
    if card.signup_bonus_points == 0:
        return None
    name = card.name.lower()
    if any(h in name for h in ["hilton", "marriott", "hyatt", "ihg", "wyndham",
                                 "choice", "best western", "bonvoy"]):
        return "hotel_points"
    if any(a in name for a in ["delta", "united", "aadvantage", "southwest", "jetblue",
                                 "alaska", "aeroplan", "british airways", "avios",
                                 "flying blue", "virgin", "spirit", "frontier"]):
        return "miles"
    # Check tags / issuer
    issuer = card.issuer.value.lower()
    if issuer in ("chase", "amex", "citi", "capital one"):
        return "points"
    # Discover / cashback cards' bonus is usually just $
    if card.signup_bonus_points < 1000:
        return "$"
    return "points"


def _build_earning_rates(card) -> dict:
    """Combine category_multipliers + base_rate into one dict."""
    rates = dict(card.category_multipliers or {})
    rates["everything_else"] = card.base_rate
    return rates


def validate_card(card) -> dict:
    """
    Produce one validated entry in the full schema. Unknown fields are
    returned as None rather than defaulted to 0, so downstream consumers
    know what is actually known vs inferred.
    """
    override = _override_for(card.card_id)

    # Honest about unknowns: when annual_fee_known=False or min_spend_known=False,
    # output None rather than a potentially misleading 0.
    annual_fee_out = card.annual_fee if getattr(card, "annual_fee_known", True) else None
    min_spend_out = card.min_spend if getattr(card, "min_spend_known", True) and card.min_spend else None
    min_spend_months_out = card.min_spend_months if min_spend_out else None

    # intro_apr_months: 0 only means "no intro APR" when override explicitly says so.
    # Otherwise it's unknown. We defer to override presence for this signal.
    has_override = override is not None

    entry = {
        "card_id": card.card_id,
        "card_name": card.name,
        "issuer": card.issuer.value,
        "card_type": "business" if ("business" in card.tags or "business" in card.name.lower()) else "personal",
        "official_url": None,
        "bonus_amount": card.signup_bonus_points if card.signup_bonus_points else None,
        "bonus_currency": _infer_bonus_currency(card),
        "min_spend_usd": min_spend_out,
        "min_spend_months": min_spend_months_out,
        "bonus_valid_to": card.offer_valid_to.isoformat() if card.offer_valid_to else None,
        "annual_fee": annual_fee_out,
        "foreign_transaction_fee_pct": None,
        "purchase_apr_range": None,
        "intro_apr": None,
        "intro_apr_months": None,
        "balance_transfer_apr_range": None,
        "cash_advance_apr": None,
        "penalty_apr": None,
        "earning_rates": _build_earning_rates(card) if card.category_multipliers else None,
        "min_credit_score": card.credit_score_min if has_override else None,
        # Default: US credit cards require SSN/ITIN unless override says otherwise.
        # A handful of issuers (BoA, Deserve, Petal, Chime) accept no-SSN apps;
        # those cards carry an explicit requires_ssn=false override.
        "requires_ssn": True,
        "counts_toward_5_24": card.counts_toward_524,
        "last_updated": date.today().isoformat(),
    }

    # Overlay override-only fields if present
    if override:
        for field in ["official_url", "card_type", "foreign_transaction_fee_pct",
                      "purchase_apr_range", "intro_apr", "intro_apr_months",
                      "balance_transfer_apr_range", "cash_advance_apr", "penalty_apr",
                      "requires_ssn"]:
            if field in override:
                entry[field] = override[field]

    # ── Validation report ──────────────────────────────────────────
    # A null value for a field is "unknown" UNLESS:
    # - The override explicitly set it to null (= confirmed-absent, e.g. CSP has no intro APR)
    # - The field is in OPTIONAL_FIELDS (bonus_valid_to, intro APRs when not offered, etc.)
    unknown_fields = []
    confirmed_absent = []
    for f in SCHEMA_FIELDS:
        if entry.get(f) is not None:
            continue
        if f in OPTIONAL_FIELDS:
            continue  # don't penalize
        # Check if override explicitly confirms the null
        if override is not None and f in override and override[f] is None:
            confirmed_absent.append(f)
            continue
        unknown_fields.append(f)

    countable_fields = [f for f in SCHEMA_FIELDS if f not in OPTIONAL_FIELDS]
    completeness = 1.0 - len(unknown_fields) / len(countable_fields)

    entry["_validation"] = {
        "completeness_score": round(completeness, 2),
        "unknown_fields": unknown_fields,
        "confirmed_absent": confirmed_absent,  # fields explicitly null via override
        "has_curated_override": override is not None,
        "critical_missing": [f for f in CRITICAL_FIELDS if entry.get(f) is None],
    }
    return entry


# ── Main validator ──────────────────────────────────────────────────

def validate_all() -> tuple[list[dict], dict]:
    """
    Validate every card. Returns (entries, summary).

    Summary contains: total cards, dedup count, coverage stats per field,
    duplicate groups found.
    """
    cards = load_card_database()

    # Defensive dedup (should already be deduped by rag_card_source,
    # but let's verify here as part of validation)
    seen_ids = Counter(c.card_id for c in cards)
    dupe_ids = {k: v for k, v in seen_ids.items() if v > 1}
    if dupe_ids:
        # Keep the highest-bonus variant
        best_by_id = {}
        for c in cards:
            ex = best_by_id.get(c.card_id)
            if ex is None or c.signup_bonus_value_usd > ex.signup_bonus_value_usd:
                best_by_id[c.card_id] = c
        cards = list(best_by_id.values())

    entries = [validate_card(c) for c in cards]

    # Coverage stats — distinguish known / confirmed-absent / unknown
    coverage = {}
    for f in SCHEMA_FIELDS:
        known = sum(1 for e in entries if e.get(f) is not None and e.get(f) != [] and e.get(f) != {})
        confirmed_absent = sum(1 for e in entries if f in e["_validation"]["confirmed_absent"])
        coverage[f] = {
            "known": known,
            "confirmed_absent": confirmed_absent,
            "total": len(entries),
            "pct_known_or_confirmed": round(100 * (known + confirmed_absent) / max(1, len(entries))),
            "optional": f in OPTIONAL_FIELDS,
        }

    summary = {
        "total_cards": len(entries),
        "duplicate_groups_merged": len(dupe_ids),
        "duplicates_removed": sum(v - 1 for v in dupe_ids.values()),
        "cards_with_override": sum(1 for e in entries if e["_validation"]["has_curated_override"]),
        "avg_completeness": round(sum(e["_validation"]["completeness_score"] for e in entries) / max(1, len(entries)), 2),
        "coverage_by_field": coverage,
        "validated_at": date.today().isoformat(),
    }
    return entries, summary


# ── CLI ───────────────────────────────────────────────────────────────

def _print_summary(summary, entries):
    print("=" * 72)
    print(f"  Card Validator Report · {summary['validated_at']}")
    print("=" * 72)
    print(f"  Total cards:             {summary['total_cards']}")
    print(f"  Duplicates merged:       {summary['duplicates_removed']} "
          f"({summary['duplicate_groups_merged']} groups)")
    print(f"  With curated override:   {summary['cards_with_override']} / {summary['total_cards']}")
    print(f"  Avg completeness:        {summary['avg_completeness']*100:.0f}%")
    print()
    print("  Field coverage (known or confirmed-absent):")
    for field, c in summary["coverage_by_field"].items():
        pct = c["pct_known_or_confirmed"]
        bar = "█" * (pct // 5) + "░" * (20 - pct // 5)
        flag = " (optional)" if c.get("optional") else ""
        absent = f" +{c['confirmed_absent']} absent" if c["confirmed_absent"] else ""
        print(f"    {field:<32s} {bar} {pct:>3d}%  ({c['known']}/{c['total']}{absent}){flag}")
    print()
    # Show cards with lowest completeness
    worst = sorted(entries, key=lambda e: e["_validation"]["completeness_score"])[:5]
    print("  Lowest-completeness cards:")
    for e in worst:
        missing = len(e["_validation"]["unknown_fields"])
        print(f"    {e['_validation']['completeness_score']*100:>3.0f}%  {e['card_name']:<45s} ({missing} unknown)")
    print()


if __name__ == "__main__":
    args = sys.argv[1:]

    if "--card" in args:
        idx = args.index("--card")
        cid = args[idx + 1] if len(args) > idx + 1 else ""
        entries, _ = validate_all()
        match = next((e for e in entries if e["card_id"] == cid), None)
        if not match:
            print(f"Card '{cid}' not found.")
            sys.exit(1)
        print(json.dumps(match, indent=2, default=str))

    elif "--json" in args:
        entries, summary = validate_all()
        print(json.dumps({"cards": entries, "summary": summary}, indent=2, default=str))

    else:
        entries, summary = validate_all()
        _print_summary(summary, entries)
