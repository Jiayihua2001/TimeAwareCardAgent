"""
models.py — Core data models for TimeAware CreditCardAgent

All agents share these data structures. The WalletSnapshot is injected
into every LLM call as structured context.
"""

from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from enum import Enum
from typing import Optional
import json


# ── Enums ──────────────────────────────────────────────────────────────

class UserType(str, Enum):
    STUDENT = "student"
    WORKING = "working"
    ESTABLISHED = "established"


class GoalType(str, Enum):
    TRAVEL = "travel"
    CASHBACK = "cashback"
    BOTH = "both"


class CardIssuer(str, Enum):
    CHASE = "Chase"
    AMEX = "Amex"
    CITI = "Citi"
    CAPITAL_ONE = "Capital One"
    BANK_OF_AMERICA = "Bank of America"
    BARCLAYS = "Barclays"
    US_BANK = "US Bank"
    DISCOVER = "Discover"
    WELLS_FARGO = "Wells Fargo"
    BILT = "Bilt"


# ── Card Definition ────────────────────────────────────────────────────

@dataclass
class CreditCard:
    """A credit card product with its current offer and rules."""
    card_id: str                          # e.g. "chase_sapphire_preferred"
    name: str                             # e.g. "Chase Sapphire Preferred"
    issuer: CardIssuer
    annual_fee: float
    signup_bonus_points: int              # count of points/miles/nights/dollars (unit in signup_bonus_currency)
    signup_bonus_value_usd: float         # estimated cash value
    min_spend: float                      # required spend for bonus
    min_spend_months: int                 # months to hit min spend
    category_multipliers: dict[str, float]  # category -> points per $1
    base_rate: float                      # points per $1 on everything else
    point_value_cpp: float               # cents per point valuation
    # Temporal fields
    offer_valid_from: date
    offer_valid_to: Optional[date]        # None = ongoing
    annual_fee_waived_year1: bool = False
    # Rule flags
    is_charge_card: bool = False          # Amex charge cards don't count for 5/24
    has_lifetime_language: bool = False   # Amex lifetime restriction
    counts_toward_524: bool = True
    # Metadata
    card_network: str = "Visa"            # Visa/Mastercard/Amex
    credit_score_min: int = 670
    tags: list[str] = field(default_factory=list)  # ["travel", "dining", "premium"]
    # Annual recurring benefits: free night certs, travel credits, Uber cash, etc.
    # (one-time signup bonus goes in signup_bonus_value_usd instead)
    annual_value_usd: float = 0.0
    # Honesty flags — False means we couldn't find a reliable source for the
    # numeric value; it's NOT the same as a confirmed $0 / no-fee card.
    # Downstream (validator, UI) should treat unknown as null rather than 0.
    annual_fee_known: bool = True
    min_spend_known: bool = True
    # Unit of the signup bonus: "points" (default), "nights" (free-night certs), "$" (cash).
    # UI renders signup bonus math differently per currency.
    signup_bonus_currency: str = "points"

    def net_first_year_value(self, monthly_spend: dict[str, float] | None = None) -> float:
        """
        Calculate first-year net value — CONSERVATIVE estimate.

        Only counts earnings on the minimum spend required to unlock the
        bonus, at the card's base rate. Rationale:
          - The bonus is guaranteed once min_spend is hit
          - Users may not actually spend heavily in this card's bonus
            categories beyond the signup period
          - Category multipliers can be added upside but shouldn't inflate
            the headline EV

        Formula: bonus_value + (min_spend × base_rate × cpp) - annual_fee

        `monthly_spend` is accepted for backwards compatibility but not
        used in the current calculation.
        """
        fee = 0 if self.annual_fee_waived_year1 else self.annual_fee
        bonus = self.signup_bonus_value_usd
        # Earnings from hitting the min-spend requirement at base rate
        min_spend_earn = self.min_spend * self.base_rate * (self.point_value_cpp / 100)
        # Annual recurring benefits (free night certs, credits, etc.)
        annual_perks = self.annual_value_usd
        return bonus + min_spend_earn + annual_perks - fee

    def is_offer_active(self, check_date: Optional[date] = None) -> bool:
        """Check if the signup bonus offer is currently active."""
        d = check_date or date.today()
        if d < self.offer_valid_from:
            return False
        if self.offer_valid_to and d > self.offer_valid_to:
            return False
        return True

    def to_dict(self) -> dict:
        d = asdict(self)
        d["issuer"] = self.issuer.value
        d["offer_valid_from"] = self.offer_valid_from.isoformat()
        d["offer_valid_to"] = self.offer_valid_to.isoformat() if self.offer_valid_to else None
        return d


# ── User's Held Card ───────────────────────────────────────────────────

@dataclass
class HeldCard:
    """A card the user currently holds or has held."""
    card_id: str
    card_name: str
    issuer: CardIssuer
    opened_date: date
    annual_fee: float
    # Bonus tracking
    bonus_earned: bool = False
    bonus_deadline: Optional[date] = None
    spend_toward_bonus: float = 0.0
    min_spend_required: float = 0.0
    # Status
    is_active: bool = True
    closed_date: Optional[date] = None
    annual_fee_next_due: Optional[date] = None
    # For 5/24 counting
    counts_toward_524: bool = True

    def months_since_opened(self, ref_date: Optional[date] = None) -> int:
        d = ref_date or date.today()
        return (d.year - self.opened_date.year) * 12 + (d.month - self.opened_date.month)

    def bonus_spend_remaining(self) -> float:
        return max(0, self.min_spend_required - self.spend_toward_bonus)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["issuer"] = self.issuer.value
        d["opened_date"] = self.opened_date.isoformat()
        d["bonus_deadline"] = self.bonus_deadline.isoformat() if self.bonus_deadline else None
        d["closed_date"] = self.closed_date.isoformat() if self.closed_date else None
        d["annual_fee_next_due"] = self.annual_fee_next_due.isoformat() if self.annual_fee_next_due else None
        return d


# ── User Profile ───────────────────────────────────────────────────────

@dataclass
class UserProfile:
    """User's financial profile."""
    name: str
    user_type: UserType
    credit_score: int
    credit_history_years: float
    monthly_spend: dict[str, float]  # category -> monthly $ amount
    goal: GoalType
    held_cards: list[HeldCard] = field(default_factory=list)
    # Previously held (for Amex lifetime rule)
    previously_held_card_ids: list[str] = field(default_factory=list)
    # Has a sole prop / side gig / registered business — governs business-card eligibility
    has_business: bool = False
    # Maximum annual fee user is willing to consider. None = no cap.
    max_annual_fee_pref: Optional[float] = None
    # How often the user travels — governs how much premium-card perk value
    # (airline credits, lounge access, Global Entry) counts toward realistic EV.
    # "rarely" / "occasional" / "frequent" (or None = unspecified)
    travel_frequency: Optional[str] = None

    @property
    def total_monthly_spend(self) -> float:
        return sum(self.monthly_spend.values())

    def to_dict(self) -> dict:
        d = {
            "name": self.name,
            "user_type": self.user_type.value,
            "credit_score": self.credit_score,
            "credit_history_years": self.credit_history_years,
            "monthly_spend": self.monthly_spend,
            "total_monthly_spend": self.total_monthly_spend,
            "goal": self.goal.value,
            "held_cards": [c.to_dict() for c in self.held_cards],
            "previously_held_card_ids": self.previously_held_card_ids,
        }
        return d


# ── Wallet Snapshot (injected into every LLM call) ────────────────────

@dataclass
class WalletSnapshot:
    """
    The complete state at a point in time.
    This is what the State Manager Agent produces and injects
    into the system prompt for the Planner Agent.
    """
    user: UserProfile
    snapshot_date: date
    # Computed fields
    cards_opened_last_24_months: int = 0
    chase_524_status: str = ""     # e.g. "3/24 — 2 slots open"
    active_bonus_chases: list[dict] = field(default_factory=list)
    upcoming_annual_fees: list[dict] = field(default_factory=list)

    def __post_init__(self):
        self._compute_524()
        self._compute_active_bonuses()
        self._compute_upcoming_fees()

    def _compute_524(self):
        cutoff = date(
            self.snapshot_date.year - 2,
            self.snapshot_date.month,
            self.snapshot_date.day
        )
        count = sum(
            1 for c in self.user.held_cards
            if c.counts_toward_524 and c.opened_date >= cutoff
        )
        self.cards_opened_last_24_months = count
        slots = max(0, 5 - count)
        self.chase_524_status = f"{count}/24 — {slots} slot{'s' if slots != 1 else ''} open"

    def _compute_active_bonuses(self):
        self.active_bonus_chases = []
        for c in self.user.held_cards:
            if not c.bonus_earned and c.bonus_deadline and c.is_active:
                remaining = c.bonus_spend_remaining()
                days_left = (c.bonus_deadline - self.snapshot_date).days
                self.active_bonus_chases.append({
                    "card": c.card_name,
                    "spend_remaining": remaining,
                    "days_left": days_left,
                    "deadline": c.bonus_deadline.isoformat(),
                })

    def _compute_upcoming_fees(self):
        self.upcoming_annual_fees = []
        for c in self.user.held_cards:
            if c.is_active and c.annual_fee_next_due and c.annual_fee > 0:
                days_until = (c.annual_fee_next_due - self.snapshot_date).days
                if 0 <= days_until <= 90:
                    self.upcoming_annual_fees.append({
                        "card": c.card_name,
                        "fee": c.annual_fee,
                        "due_date": c.annual_fee_next_due.isoformat(),
                        "days_until": days_until,
                    })

    def to_prompt_json(self) -> str:
        """Serialize to compact JSON for system prompt injection.

        Includes the FULL user profile so the LLM planner has every piece
        of info the user provided — demographic (user_type, credit_score,
        credit_history), goal, business-eligibility, spending breakdown,
        every held card with fees and open dates, bonus-chase state, and
        the Amex-lifetime-blocking list.
        """
        data = {
            "snapshot_date": self.snapshot_date.isoformat(),
            "user": {
                "name": self.user.name,
                "user_type": self.user.user_type.value,
                "credit_score": self.user.credit_score,
                "credit_history_years": self.user.credit_history_years,
                "goal": self.user.goal.value,
                "has_business": self.user.has_business,
                "max_annual_fee_pref": self.user.max_annual_fee_pref,
                "travel_frequency": self.user.travel_frequency,
                "monthly_spend": self.user.monthly_spend,
                "total_monthly_spend": self.user.total_monthly_spend,
            },
            "current_cards": [
                {
                    "card_id": c.card_id,
                    "name": c.card_name,
                    "issuer": c.issuer.value,
                    "opened": c.opened_date.isoformat(),
                    "annual_fee": c.annual_fee,
                    "bonus_earned": c.bonus_earned,
                    "active": c.is_active,
                }
                for c in self.user.held_cards
            ],
            "chase_524_status": self.chase_524_status,
            "active_bonus_chases": self.active_bonus_chases,
            "upcoming_annual_fees": self.upcoming_annual_fees,
            "previously_held_ids": self.user.previously_held_card_ids,
        }
        return json.dumps(data, indent=2)
