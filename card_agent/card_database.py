"""
card_database.py — Curated credit card knowledge base

Loads the card database from card_database.json.
To add/update cards, edit the JSON file directly.
"""

from __future__ import annotations
import json
import os
from datetime import date
from typing import Optional
from models import CreditCard, CardIssuer

_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "card_database.json")

# Map issuer string to CardIssuer enum
_ISSUER_MAP = {v.value: v for v in CardIssuer}


def _parse_date(s: Optional[str]) -> Optional[date]:
    if s is None:
        return None
    return date.fromisoformat(s)


def _card_from_dict(d: dict) -> CreditCard:
    return CreditCard(
        card_id=d["card_id"],
        name=d["name"],
        issuer=_ISSUER_MAP[d["issuer"]],
        annual_fee=d["annual_fee"],
        signup_bonus_points=d["signup_bonus_points"],
        signup_bonus_value_usd=d["signup_bonus_value_usd"],
        min_spend=d["min_spend"],
        min_spend_months=d["min_spend_months"],
        category_multipliers=d["category_multipliers"],
        base_rate=d["base_rate"],
        point_value_cpp=d["point_value_cpp"],
        offer_valid_from=_parse_date(d["offer_valid_from"]),
        offer_valid_to=_parse_date(d.get("offer_valid_to")),
        annual_fee_waived_year1=d.get("annual_fee_waived_year1", False),
        is_charge_card=d.get("is_charge_card", False),
        has_lifetime_language=d.get("has_lifetime_language", False),
        counts_toward_524=d.get("counts_toward_524", True),
        card_network=d.get("card_network", "Visa"),
        credit_score_min=d.get("credit_score_min", 670),
        tags=d.get("tags", []),
    )


_cache: list[CreditCard] | None = None


def load_card_database() -> list[CreditCard]:
    """Load the curated card database from card_database.json."""
    global _cache
    if _cache is not None:
        return _cache
    with open(_DB_PATH, "r") as f:
        data = json.load(f)
    _cache = [_card_from_dict(c) for c in data["cards"]]
    return _cache


def get_card_by_id(card_id: str) -> CreditCard | None:
    """Lookup a single card by its ID."""
    for card in load_card_database():
        if card.card_id == card_id:
            return card
    return None


def get_active_offers(check_date: date | None = None) -> list[CreditCard]:
    """Return only cards with currently active signup offers."""
    d = check_date or date.today()
    return [c for c in load_card_database() if c.is_offer_active(d)]


def get_cards_by_issuer(issuer: CardIssuer) -> list[CreditCard]:
    """Filter cards by issuer."""
    return [c for c in load_card_database() if c.issuer == issuer]
