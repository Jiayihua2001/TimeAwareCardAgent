"""
rag_card_source.py — Build CreditCard objects from live RAG data

Replaces the static card_database.json with live-scraped data from
Doctor of Credit and US Credit Card Guide.

Provides the same interface as card_database.py (get_card_by_id,
load_card_database, get_active_offers) so the constraint verifier
and simulator work unchanged.

Data flow:
    DocCrawler.structured_offers → DocCardOffer → CreditCard
"""

from __future__ import annotations
import re
from datetime import date
from typing import Optional
from dataclasses import field

from models import CreditCard, CardIssuer
from data_crawler import DocCrawler, DocCardOffer


# ── Curated override layer (stable metadata RAG can't reliably scrape) ──

_OVERRIDES_PATH = None  # lazy-loaded
_overrides_cache = None


def _load_overrides():
    """Load card_overrides.json — stable fee/multipliers/min_spend per card."""
    global _overrides_cache, _OVERRIDES_PATH
    if _overrides_cache is not None:
        return _overrides_cache
    import json as _j, os as _o
    _OVERRIDES_PATH = _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "card_overrides.json")
    try:
        with open(_OVERRIDES_PATH, "r") as f:
            data = _j.load(f)
        _overrides_cache = data.get("overrides", [])
    except Exception as e:
        print(f"[Overrides] Could not load: {e}")
        _overrides_cache = []
    return _overrides_cache


def _find_override(card_name: str) -> Optional[dict]:
    """Find a curated override for this card name (fuzzy contains match)."""
    name_lower = card_name.lower()
    for entry in _load_overrides():
        matches = entry.get("match", [])
        excludes = entry.get("exclude", [])
        if any(ex in name_lower for ex in excludes):
            continue
        if any(m in name_lower for m in matches):
            return entry
    return None


# ── Issuer Detection ─────────────────────────────────────────────────

_ISSUER_PATTERNS: list[tuple[str, CardIssuer]] = [
    ("chase", CardIssuer.CHASE),
    ("amex", CardIssuer.AMEX),
    ("american express", CardIssuer.AMEX),
    ("citi", CardIssuer.CITI),
    ("capital one", CardIssuer.CAPITAL_ONE),
    ("bank of america", CardIssuer.BANK_OF_AMERICA),
    ("boa ", CardIssuer.BANK_OF_AMERICA),
    ("barclays", CardIssuer.BARCLAYS),
    ("u.s. bank", CardIssuer.US_BANK),
    ("us bank", CardIssuer.US_BANK),
    ("discover", CardIssuer.DISCOVER),
    ("wells fargo", CardIssuer.WELLS_FARGO),
    ("bilt", CardIssuer.BILT),
    # Add more as needed:
    ("synchrony", CardIssuer.DISCOVER),   # map uncommon issuers to closest
    ("penfed", CardIssuer.DISCOVER),
    ("navy federal", CardIssuer.DISCOVER),
    ("fidelity", CardIssuer.DISCOVER),
    ("sofi", CardIssuer.DISCOVER),
    ("pnc", CardIssuer.DISCOVER),
    ("regions", CardIssuer.DISCOVER),
    ("apple", CardIssuer.DISCOVER),
    ("huntington", CardIssuer.DISCOVER),
    ("truist", CardIssuer.DISCOVER),
]


def _detect_issuer(name: str) -> CardIssuer:
    """Detect the card issuer from the card name."""
    name_lower = name.lower()
    for pattern, issuer in _ISSUER_PATTERNS:
        if pattern in name_lower:
            return issuer
    return CardIssuer.DISCOVER  # fallback for unknown issuers


# ── Card ID Generation ───────────────────────────────────────────────

def _generate_card_id(name: str, section: str | None = None) -> str:
    """
    Generate a stable card_id from the card name.

    If section='business' and 'business' isn't already in the name,
    appends '_business' so personal and business cards with similar
    names don't collide (e.g. Chase IHG Premier personal vs business).
    """
    slug = re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')
    if section == "business" and "business" not in slug:
        slug = slug + "_business"
    return slug[:70]


# ── Point Value Estimation (FrequentMiler RRVs) ──────────────────────
#
# Authoritative source: https://frequentmiler.com/reasonable-redemption-values-rrvs/
# Stored in rrv_values.json alongside this file. See that file for the
# complete table of cents-per-point values and card→program mappings.

import json as _json_rrv
import os as _os_rrv

_RRV_PATH = _os_rrv.path.join(_os_rrv.path.dirname(_os_rrv.path.abspath(__file__)), "rrv_values.json")
_rrv_cache = None


def _load_rrv() -> dict:
    """Load FrequentMiler RRV table from disk (cached)."""
    global _rrv_cache
    if _rrv_cache is not None:
        return _rrv_cache
    try:
        with open(_RRV_PATH, "r") as f:
            _rrv_cache = _json_rrv.load(f)
    except Exception as e:
        print(f"[RRV] Could not load rrv_values.json: {e}")
        _rrv_cache = {"fallbacks": {"unknown": 1.0}}
    return _rrv_cache


def _estimate_point_value_cpp(card_name: str, issuer: CardIssuer, bonus_currency: str) -> tuple[float, str]:
    """
    Look up cents-per-point using FrequentMiler RRVs.

    Returns: (cpp, source) where source is one of:
      - "cash" — bonus is already in dollars
      - "nights" — hotel free nights (caller uses $200/night)
      - "rrv:<program name>" — matched a FrequentMiler RRV entry
      - "rrv_fallback:<category>" — no keyword match, using category fallback
    """
    if bonus_currency == "$":
        return 1.0, "cash"
    if bonus_currency == "nights":
        return 1.0, "nights"

    rrv = _load_rrv()
    name_lower = card_name.lower()

    # Step 1: keyword match on card name → program
    # Check longer keywords first (more specific wins)
    keywords = rrv.get("card_to_program_keywords", {})
    for kw in sorted(keywords.keys(), key=len, reverse=True):
        if kw.startswith("_"):
            continue
        if kw in name_lower:
            program = keywords[kw]
            if program == "cashback":
                return 1.0, "rrv:cashback"
            # Step 2: program → CPP (check transferable, airlines, hotels, other)
            for bucket in ("transferable", "airlines", "hotels", "other"):
                bucket_table = rrv.get(bucket, {})
                if program in bucket_table:
                    return bucket_table[program], f"rrv:{program}"
            # Program referenced but not in RRV table — use category fallback
            break

    # Step 3: no keyword match — use bonus_currency hint for fallback
    fallbacks = rrv.get("fallbacks", {})
    name_is_hotel = any(h in name_lower for h in ["hilton", "marriott", "hyatt", "ihg", "wyndham",
                                                      "choice", "best western", "radisson", "accor",
                                                      "bonvoy", "hotel"])
    name_is_airline = any(a in name_lower for a in ["air ", "airlines", "miles", "airways", "aeroplan",
                                                         "klm", "flying blue", "skymiles", "mileageplus",
                                                         "aadvantage", "southwest", "jetblue", "alaska",
                                                         "avios", "virgin", "spirit", "frontier", "hawaiian"])
    if name_is_hotel:
        return fallbacks.get("unknown_hotel", 0.65), "rrv_fallback:unknown_hotel"
    if name_is_airline:
        return fallbacks.get("unknown_miles", 1.2), "rrv_fallback:unknown_miles"

    return fallbacks.get("unknown", 1.0), "rrv_fallback:unknown"


def _classify_cpp_override(card_name: str, issuer: CardIssuer, bonus_currency: str, override_cpp: float) -> str:
    """
    Given an override point_value_cpp, decide what its real provenance is.

    Most "override" values are actually just the FrequentMiler RRV that we
    pre-seeded. Labeling them "curated (hand-verified)" is misleading. This
    function checks: does the override match what RRV would have picked
    anyway? If so, credit the RRV honestly. If not, flag as a deliberate
    adjustment and surface what RRV would have said.

    Returns: a cpp_source string, one of
      - "rrv:<program>"                — override matches RRV exactly
      - "curated_adj:<program>:<rrv>"  — override deviates from RRV (hand-adjusted)
      - "curated"                      — no RRV match available to compare against
    """
    TOL = 0.05  # cents — anything within 0.05¢ is "effectively the RRV"
    # Look up the card's loyalty program directly (bypassing the cash/nights
    # short-circuits, since those apply to bonus valuation, not to spend-earn cpp).
    rrv = _load_rrv()
    name_lower = card_name.lower()
    program = None
    for kw in sorted(rrv.get("card_to_program_keywords", {}).keys(), key=len, reverse=True):
        if kw.startswith("_"):
            continue
        if kw in name_lower:
            program = rrv["card_to_program_keywords"][kw]
            break

    if program and program != "cashback":
        for bucket in ("transferable", "airlines", "hotels", "other"):
            if program in rrv.get(bucket, {}):
                rrv_cpp = rrv[bucket][program]
                if abs(override_cpp - rrv_cpp) <= TOL:
                    return f"rrv:{program}"
                return f"curated_adj:{program}:{rrv_cpp:.2f}"
    # No RRV program matched — override stands on its own
    return "curated"


def _estimate_night_value_usd(num_nights: int, card_name: str) -> tuple[float, str]:
    """
    Estimate the USD value of N free-night certificates for a hotel co-brand card.
    Uses typical point-cap × FrequentMiler hotel RRV.

    Returns: (usd_value, source_note)
    """
    rrv = _load_rrv()
    hotels = rrv.get("hotels", {})
    n = card_name.lower()

    # Typical point caps for free-night certs on common cards (community consensus)
    if "marriott" in n or "bonvoy" in n:
        points_per_night = 50000
        cpp = hotels.get("marriott bonvoy", 0.77)
        program = "marriott bonvoy"
    elif "hyatt" in n:
        points_per_night = 30000  # Cat 4 cap on Chase Hyatt card
        cpp = hotels.get("world of hyatt", 1.7)
        program = "world of hyatt"
    elif "ihg" in n:
        points_per_night = 40000
        cpp = hotels.get("ihg one rewards", 0.61)
        program = "ihg one rewards"
    elif "hilton" in n:
        # Hilton varies widely; weekend night typical cost ~95K for mid-tier
        points_per_night = 95000
        cpp = hotels.get("hilton honors", 0.41)
        program = "hilton honors"
    elif "best western" in n:
        points_per_night = 40000
        cpp = hotels.get("best western", 0.61)
        program = "best western"
    elif "wyndham" in n:
        points_per_night = 30000
        cpp = hotels.get("wyndham rewards", 0.67)
        program = "wyndham rewards"
    elif "choice" in n:
        points_per_night = 35000
        cpp = hotels.get("choice privileges", 0.75)
        program = "choice privileges"
    else:
        # Unknown hotel — conservative estimate
        points_per_night = 30000
        cpp = 0.65
        program = "unknown hotel"

    return num_nights * points_per_night * cpp / 100.0, f"nights:{program}@{points_per_night//1000}K"


def _estimate_bonus_value(bonus_points: int, bonus_currency: str, issuer: CardIssuer, card_name: str = "") -> float:
    """Estimate the USD value of a signup bonus using FrequentMiler RRVs."""
    if bonus_currency == "$":
        return float(bonus_points)
    if bonus_currency == "nights":
        value, _ = _estimate_night_value_usd(bonus_points, card_name)
        return value
    cpp, _ = _estimate_point_value_cpp(card_name, issuer, bonus_currency)
    return bonus_points * cpp / 100.0


# Legacy shim — some call sites still reference the old name
_POINT_VALUES = {}  # no longer used for lookups; kept for backwards compat


# ── DocCardOffer → CreditCard ────────────────────────────────────────

def offer_to_credit_card(offer: DocCardOffer) -> CreditCard:
    """
    Convert a structured DoC offer into a CreditCard object.

    Hybrid architecture:
      - RAG (DoC scrape) provides dynamic info: current bonus, expiry, rank, section
      - Curated overrides (card_overrides.json) provide stable info:
        annual fee, min_spend, category_multipliers, point_value_cpp, rule flags
      - Falls back to parsed values when no override exists
    """
    issuer = _detect_issuer(offer.card_name)
    override = _find_override(offer.card_name)
    card_id = (override and override.get("card_id")) or _generate_card_id(offer.card_name, offer.section)

    bonus_pts = offer.bonus_points or 0
    bonus_currency = offer.bonus_currency

    # ── Fields where RAG wins (dynamic) ───────────────────────────
    # Bonus amount always comes from RAG — that's the live offer
    # Expiry date from RAG (offers change)

    # ── Fields where OVERRIDE wins if present (stable) ─────────────
    cpp_source = None
    if override:
        # Override presence = confirmed source for fee/spend even if value is 0
        annual_fee = override.get("annual_fee")
        if annual_fee is None:
            annual_fee = offer.annual_fee if offer.annual_fee is not None else 0.0
            annual_fee_known = offer.annual_fee is not None
        else:
            annual_fee_known = True

        min_spend = override.get("min_spend")
        if min_spend is None:
            min_spend = offer.min_spend if offer.min_spend is not None else 0.0
            min_spend_known = offer.min_spend is not None
        else:
            min_spend_known = True

        annual_fee_waived_y1 = override.get("annual_fee_waived_year1", offer.annual_fee_waived_y1)
        min_spend_months = override.get("min_spend_months", offer.min_spend_months or 3)
        category_multipliers = override.get("category_multipliers", {})
        base_rate = override.get("base_rate", 1.0)
        has_lifetime = override.get("has_lifetime_language", issuer == CardIssuer.AMEX)
        counts_524 = override.get("counts_toward_524", offer.section != "business")
        is_charge = override.get("is_charge_card", False)
        credit_score_min = override.get("credit_score_min", 670)
        annual_value_usd = override.get("annual_value_usd", 0.0)
        # Issuer override
        issuer_str = override.get("issuer")
        if issuer_str:
            for e in CardIssuer:
                if e.value == issuer_str:
                    issuer = e
                    break
        # CPP: override wins, otherwise RRV lookup. When override matches RRV,
        # attribute it honestly to RRV rather than "curated".
        if override.get("point_value_cpp") is not None:
            cpp = override["point_value_cpp"]
            cpp_source = _classify_cpp_override(offer.card_name, issuer, bonus_currency, cpp)
        else:
            cpp, cpp_source = _estimate_point_value_cpp(offer.card_name, issuer, bonus_currency)
    else:
        # No override — use parsed values, be honest about gaps
        annual_fee = offer.annual_fee if offer.annual_fee is not None else 0.0
        annual_fee_known = offer.annual_fee is not None   # None means "we didn't find it"
        annual_fee_waived_y1 = offer.annual_fee_waived_y1
        min_spend = offer.min_spend if offer.min_spend is not None else 0.0
        min_spend_known = offer.min_spend is not None
        min_spend_months = offer.min_spend_months or 3
        category_multipliers = {}
        base_rate = 1.0
        cpp, cpp_source = _estimate_point_value_cpp(offer.card_name, issuer, bonus_currency)
        has_lifetime = issuer == CardIssuer.AMEX
        counts_524 = offer.section != "business"
        is_charge = ("charge" in offer.body_text.lower()
                     or ("platinum" in offer.card_name.lower() and issuer == CardIssuer.AMEX))
        credit_score_min = 670
        annual_value_usd = 0.0

    # Override the DoC-scraped bonus when the curated entry provides one.
    # DoC sometimes scrapes the wrong promo section (e.g. Marriott Business
    # was picking up a "5 nights" offer when the public welcome is 175K points).
    # The override fields are:
    #   signup_bonus_points:   int                         — forces the number
    #   signup_bonus_currency: "points" | "nights" | "$"   — forces the unit
    if override:
        if override.get("signup_bonus_points") is not None:
            bonus_pts = int(override["signup_bonus_points"])
        if override.get("signup_bonus_currency") is not None:
            bonus_currency = override["signup_bonus_currency"]

    # Compute bonus USD value — uses hotel RRVs for "nights" bonuses
    if offer.bonus_value_usd and not (override and override.get("signup_bonus_points") is not None):
        # Trust DoC's pre-computed USD only when we didn't override the bonus count
        bonus_value = offer.bonus_value_usd
    elif bonus_currency == "$":
        bonus_value = float(bonus_pts)
    elif bonus_currency == "nights":
        bonus_value, _ = _estimate_night_value_usd(bonus_pts, offer.card_name)
    else:
        bonus_value = bonus_pts * cpp / 100.0

    # Card network
    if issuer == CardIssuer.AMEX:
        network = "Amex"
    elif issuer == CardIssuer.DISCOVER:
        network = "Discover"
    else:
        network = "Visa"

    tags = [offer.section]
    if offer.is_highest_ever:
        tags.append("highest_ever")
    if override:
        tags.append("curated")
    # Embed the CPP source in tags so the API/UI can show it
    # Format: "cpp:<source>" where source is "curated", "card_family:marriott", "issuer_default:Chase", etc.
    if cpp_source:
        tags.append(f"cpp:{cpp_source}")

    # Prefer curated display_name over DoC's scraped card name when available —
    # DoC often uses generic headers like "American Express Delta" that don't
    # identify which variant (Blue/Gold/Platinum/Reserve) the offer is for.
    display_name = (override.get("display_name") if override else None) or offer.card_name

    return CreditCard(
        card_id=card_id,
        name=display_name,
        issuer=issuer,
        annual_fee=annual_fee,
        signup_bonus_points=bonus_pts,
        signup_bonus_value_usd=bonus_value,
        min_spend=min_spend,
        min_spend_months=min_spend_months,
        category_multipliers=category_multipliers,
        base_rate=base_rate,
        point_value_cpp=cpp,
        offer_valid_from=date.today(),
        offer_valid_to=offer.expiry_date,
        annual_fee_waived_year1=annual_fee_waived_y1,
        is_charge_card=is_charge,
        has_lifetime_language=has_lifetime,
        counts_toward_524=counts_524,
        card_network=network,
        credit_score_min=credit_score_min,
        tags=tags,
        annual_value_usd=annual_value_usd,
        annual_fee_known=annual_fee_known,
        min_spend_known=min_spend_known,
        signup_bonus_currency=bonus_currency,
    )


# ── Live Card Database (RAG-backed, disk-cached) ────────────────────

import json as _json
import os as _os
from dataclasses import asdict as _asdict

_rag_cache: list[CreditCard] | None = None
_rag_offers_cache: list[DocCardOffer] | None = None

_CACHE_PATH = _os.path.join(
    _os.path.dirname(_os.path.abspath(__file__)),
    "rag_card_cache.json",
)


def _save_cache(cards: list[CreditCard], offers: list[DocCardOffer]):
    """Persist scraped cards + offers to disk so we survive DoC blocks."""
    try:
        payload = {
            "saved_at": date.today().isoformat(),
            "cards": [_card_to_json(c) for c in cards],
            "offers": [_asdict(o) for o in offers],
        }
        # Handle date objects in offers
        for o in payload["offers"]:
            if o.get("expiry_date"):
                o["expiry_date"] = o["expiry_date"].isoformat() if hasattr(o["expiry_date"], "isoformat") else o["expiry_date"]
        with open(_CACHE_PATH, "w") as f:
            _json.dump(payload, f, indent=2)
    except Exception as e:
        print(f"[RAG Card Source] Cache save failed: {e}")


def _card_to_json(c: CreditCard) -> dict:
    return {
        "card_id": c.card_id,
        "name": c.name,
        "issuer": c.issuer.value,
        "annual_fee": c.annual_fee,
        "signup_bonus_points": c.signup_bonus_points,
        "signup_bonus_value_usd": c.signup_bonus_value_usd,
        "min_spend": c.min_spend,
        "min_spend_months": c.min_spend_months,
        "category_multipliers": c.category_multipliers,
        "base_rate": c.base_rate,
        "point_value_cpp": c.point_value_cpp,
        "offer_valid_from": c.offer_valid_from.isoformat(),
        "offer_valid_to": c.offer_valid_to.isoformat() if c.offer_valid_to else None,
        "annual_fee_waived_year1": c.annual_fee_waived_year1,
        "is_charge_card": c.is_charge_card,
        "has_lifetime_language": c.has_lifetime_language,
        "counts_toward_524": c.counts_toward_524,
        "card_network": c.card_network,
        "credit_score_min": c.credit_score_min,
        "tags": c.tags,
        "annual_value_usd": c.annual_value_usd,
        "annual_fee_known": c.annual_fee_known,
        "min_spend_known": c.min_spend_known,
        "signup_bonus_currency": c.signup_bonus_currency,
    }


def _card_from_json(d: dict) -> CreditCard:
    issuer_map = {v.value: v for v in CardIssuer}
    return CreditCard(
        card_id=d["card_id"],
        name=d["name"],
        issuer=issuer_map.get(d["issuer"], CardIssuer.DISCOVER),
        annual_fee=d["annual_fee"],
        signup_bonus_points=d["signup_bonus_points"],
        signup_bonus_value_usd=d["signup_bonus_value_usd"],
        min_spend=d["min_spend"],
        min_spend_months=d["min_spend_months"],
        category_multipliers=d.get("category_multipliers", {}),
        base_rate=d.get("base_rate", 1.0),
        point_value_cpp=d["point_value_cpp"],
        offer_valid_from=date.fromisoformat(d["offer_valid_from"]),
        offer_valid_to=date.fromisoformat(d["offer_valid_to"]) if d.get("offer_valid_to") else None,
        annual_fee_waived_year1=d.get("annual_fee_waived_year1", False),
        is_charge_card=d.get("is_charge_card", False),
        has_lifetime_language=d.get("has_lifetime_language", False),
        counts_toward_524=d.get("counts_toward_524", True),
        card_network=d.get("card_network", "Visa"),
        credit_score_min=d.get("credit_score_min", 670),
        tags=d.get("tags", []),
        annual_value_usd=d.get("annual_value_usd", 0.0),
        annual_fee_known=d.get("annual_fee_known", True),
        min_spend_known=d.get("min_spend_known", True),
        signup_bonus_currency=d.get("signup_bonus_currency", "points"),
    )


def _load_cache() -> tuple[list[CreditCard], list[DocCardOffer]] | None:
    """Load last successful scrape from disk."""
    if not _os.path.exists(_CACHE_PATH):
        return None
    try:
        with open(_CACHE_PATH, "r") as f:
            payload = _json.load(f)
        cards = [_card_from_json(d) for d in payload.get("cards", [])]
        # Rebuild offers (partial — enough for structured_offers usage)
        offers = []
        for o in payload.get("offers", []):
            expiry = None
            if o.get("expiry_date"):
                try:
                    expiry = date.fromisoformat(o["expiry_date"])
                except Exception:
                    pass
            offers.append(DocCardOffer(
                card_name=o.get("card_name", ""),
                heading=o.get("heading", ""),
                section=o.get("section", "personal"),
                rank=o.get("rank", 0),
                review_url=o.get("review_url", ""),
                body_text=o.get("body_text", ""),
                bonus_points=o.get("bonus_points"),
                bonus_currency=o.get("bonus_currency", "points"),
                bonus_value_usd=o.get("bonus_value_usd"),
                annual_fee=o.get("annual_fee"),
                annual_fee_waived_y1=o.get("annual_fee_waived_y1", False),
                min_spend=o.get("min_spend"),
                min_spend_months=o.get("min_spend_months"),
                expiry_date=expiry,
                is_highest_ever=o.get("is_highest_ever", False),
            ))
        return cards, offers
    except Exception as e:
        print(f"[RAG Card Source] Cache load failed: {e}")
        return None


def _ensure_loaded(force_scrape: bool = False):
    """
    Load card data, preferring this order:
      1. In-memory cache (fastest)
      2. Live scrape (if fresh data requested or no disk cache)
      3. Disk cache (fallback when scrape fails/blocked)
    """
    global _rag_cache, _rag_offers_cache
    if _rag_cache is not None and not force_scrape:
        return

    # Try live scrape
    try:
        print("[RAG Card Source] Scraping DoC for live card data...")
        crawler = DocCrawler()
        crawler._scrape_best_offers_page()
        offers = crawler.structured_offers

        if offers:
            _rag_offers_cache = offers
            built = []
            for offer in offers:
                try:
                    card = offer_to_credit_card(offer)
                    built.append(card)
                except Exception as e:
                    print(f"[RAG Card Source] Error converting '{offer.card_name}': {e}")

            # Dedupe: keep the variant with the highest signup_bonus_value_usd
            # (DoC sometimes lists the same card twice with different offers)
            seen = {}
            for c in built:
                existing = seen.get(c.card_id)
                if existing is None or c.signup_bonus_value_usd > existing.signup_bonus_value_usd:
                    seen[c.card_id] = c
            _rag_cache = list(seen.values())
            dropped = len(built) - len(_rag_cache)
            if dropped:
                print(f"[RAG Card Source] Deduped {dropped} variant rows (kept highest-EV offer per card_id)")

            if _rag_cache:
                print(f"[RAG Card Source] Scraped {len(_rag_cache)} unique cards; saving to disk cache.")
                _save_cache(_rag_cache, _rag_offers_cache)
                return
    except Exception as e:
        print(f"[RAG Card Source] Live scrape failed: {e}")

    # Fallback: disk cache
    print("[RAG Card Source] Falling back to disk cache...")
    cached = _load_cache()
    if cached:
        _rag_cache, _rag_offers_cache = cached
        print(f"[RAG Card Source] Loaded {len(_rag_cache)} cards from disk cache.")
        return

    # Neither worked
    _rag_cache = []
    _rag_offers_cache = []
    print("[RAG Card Source] WARNING: No card data available (scrape blocked, no cache).")


def _synthesize_from_override(entry: dict) -> CreditCard:
    """
    Build a CreditCard from a curated override entry even when DoC doesn't
    list the card on its current best-offers page. Uses the most recent
    bonus from trends if available, otherwise marks as "offer varies".
    """
    card_id = entry.get("card_id") or _generate_card_id(entry.get("match", ["Unknown"])[0])
    # Best-effort name: prefer display_name, else capitalize the first match pattern
    display_name = entry.get("display_name") or _pretty_name_from_match(entry.get("match", ["Unknown Card"]))

    issuer_str = entry.get("issuer", "Discover")
    issuer = CardIssuer.DISCOVER
    for e in CardIssuer:
        if e.value == issuer_str:
            issuer = e
            break

    # Pull most recent bonus from trend database
    bonus_pts = 0
    bonus_currency = "points"
    bonus_value = 0.0
    try:
        from historical_trends import load_trends, find_card_trend
        trend = find_card_trend(display_name, load_trends())
        if trend and trend.data_points:
            latest = trend.data_points[-1]
            bonus_pts = latest.bonus_points
            bonus_currency = latest.bonus_currency
    except Exception:
        pass

    # CPP: override wins, else RRV lookup. When override matches RRV,
    # attribute honestly to RRV rather than "curated".
    if entry.get("point_value_cpp") is not None:
        cpp = entry["point_value_cpp"]
        cpp_source = _classify_cpp_override(display_name, issuer, bonus_currency, cpp)
    else:
        cpp, cpp_source = _estimate_point_value_cpp(display_name, issuer, bonus_currency)

    if bonus_currency == "$":
        bonus_value = float(bonus_pts)
    elif bonus_currency == "nights":
        bonus_value, _ = _estimate_night_value_usd(bonus_pts, display_name)
    else:
        bonus_value = bonus_pts * cpp / 100.0

    if issuer == CardIssuer.AMEX:
        network = "Amex"
    elif issuer == CardIssuer.DISCOVER:
        network = "Discover"
    else:
        network = "Visa"

    return CreditCard(
        card_id=card_id,
        name=display_name,
        issuer=issuer,
        annual_fee=entry.get("annual_fee", 0.0),
        signup_bonus_points=bonus_pts,
        signup_bonus_value_usd=bonus_value,
        min_spend=entry.get("min_spend", 0.0),
        min_spend_months=entry.get("min_spend_months", 3),
        category_multipliers=entry.get("category_multipliers", {}),
        base_rate=entry.get("base_rate", 1.0),
        point_value_cpp=cpp,
        offer_valid_from=date.today(),
        offer_valid_to=None,
        annual_fee_waived_year1=entry.get("annual_fee_waived_year1", False),
        is_charge_card=entry.get("is_charge_card", False),
        has_lifetime_language=entry.get("has_lifetime_language", issuer == CardIssuer.AMEX),
        counts_toward_524=entry.get("counts_toward_524", True),
        card_network=network,
        credit_score_min=entry.get("credit_score_min", 670),
        tags=["curated", "off_doc", f"cpp:{cpp_source}"] + (["synthesized"] if bonus_pts == 0 else []),
        annual_value_usd=entry.get("annual_value_usd", 0.0),
        # Override presence = confirmed source
        annual_fee_known=entry.get("annual_fee") is not None,
        min_spend_known=entry.get("min_spend") is not None,
        signup_bonus_currency=bonus_currency,
    )


def _pretty_name_from_match(match_patterns: list[str]) -> str:
    """Turn ['chase sapphire preferred'] into 'Chase Sapphire Preferred'."""
    if not match_patterns:
        return "Unknown Card"
    first = match_patterns[0]
    # Title-case, preserve common abbreviations
    parts = []
    for w in first.split():
        if w.lower() in ("ihg", "amex", "usb", "boa", "us", "u.s."):
            parts.append(w.upper())
        else:
            parts.append(w.capitalize())
    return " ".join(parts)


_merged_cache: list[CreditCard] | None = None


def load_card_database() -> list[CreditCard]:
    """
    Load the live card database (cached).

    Returns the union of:
      1. Cards currently on DoC best-offers (fresh bonus info)
      2. Curated cards from card_overrides.json that AREN'T on DoC today
         (synthesized so users can still find well-known cards in their wallet)
    """
    global _merged_cache
    if _merged_cache is not None:
        return _merged_cache

    _ensure_loaded()
    cards = list(_rag_cache)
    known_ids = {c.card_id for c in cards}

    for entry in _load_overrides():
        cid = entry.get("card_id")
        if not cid or cid in known_ids:
            continue

        matches = [m.lower() for m in entry.get("match", [])]
        excludes = [e.lower() for e in entry.get("exclude", [])]

        def doc_card_matches_this_override(card_name: str) -> bool:
            n = card_name.lower()
            if any(ex in n for ex in excludes):
                return False
            return any(m in n for m in matches)

        if any(doc_card_matches_this_override(c.name) for c in cards):
            continue

        try:
            cards.append(_synthesize_from_override(entry))
            known_ids.add(cid)
        except Exception as e:
            print(f"[RAG Card Source] Error synthesizing '{cid}': {e}")

    _merged_cache = cards
    return cards


def get_card_by_id(card_id: str) -> CreditCard | None:
    """Lookup a single card by its ID (checks both live scrape + curated)."""
    for card in load_card_database():
        if card.card_id == card_id:
            return card
    return None


def get_active_offers(check_date: date | None = None) -> list[CreditCard]:
    """Return only cards with currently active signup offers."""
    _ensure_loaded()
    d = check_date or date.today()
    return [c for c in _rag_cache if c.is_offer_active(d)]


def get_cards_by_issuer(issuer: CardIssuer) -> list[CreditCard]:
    """Filter cards by issuer."""
    _ensure_loaded()
    return [c for c in _rag_cache if c.issuer == issuer]


def get_structured_offers() -> list[DocCardOffer]:
    """Access the raw structured DoC offers."""
    _ensure_loaded()
    return _rag_offers_cache


def clear_cache():
    """Force a fresh scrape on next access."""
    global _rag_cache, _rag_offers_cache, _merged_cache
    _rag_cache = None
    _merged_cache = None
    _rag_offers_cache = None


# ── CLI ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("  RAG Card Source — Live CreditCard objects from Doctor of Credit")
    print("=" * 70)

    cards = load_card_database()

    print(f"\n  Total cards: {len(cards)}")
    print(f"  Personal: {sum(1 for c in cards if 'personal' in c.tags)}")
    print(f"  Business: {sum(1 for c in cards if 'business' in c.tags)}")

    print(f"\n  {'#':<4s} {'Card Name':<45s} {'Issuer':<15s} {'Bonus':<12s} {'Fee':<8s} "
          f"{'Spend':<12s} {'Months':<7s}")
    print(f"  {'-'*105}")

    for i, card in enumerate(cards[:30], 1):
        bonus = f"{card.signup_bonus_points:,}" if card.signup_bonus_points else "-"
        fee = f"${card.annual_fee:.0f}" if card.annual_fee else "$0"
        spend = f"${card.min_spend:,.0f}" if card.min_spend else "-"
        months = str(card.min_spend_months) if card.min_spend else "-"

        print(f"  {i:<4d} {card.name:<45s} {card.issuer.value:<15s} {bonus:<12s} {fee:<8s} "
              f"{spend:<12s} {months:<7s}")

    print()
