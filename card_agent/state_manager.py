"""
state_manager.py — State Manager Agent

Maintains the user's WalletSnapshot and decides which parts of the
profile are relevant for each query type, to save context window tokens.
"""

from __future__ import annotations
from datetime import date
from models import (
    UserProfile, WalletSnapshot, HeldCard, CardIssuer,
    UserType, GoalType,
)


class StateManagerAgent:
    """
    Agent 1: Maintains a live WalletSnapshot.

    Responsibilities:
    - Build and update the user's financial state
    - Produce minimal, query-relevant context for the Planner
    - Track state changes over time (e.g., after a new card is opened)
    """

    def __init__(self, user: UserProfile):
        self.user = user
        self._snapshot: WalletSnapshot | None = None

    def get_snapshot(self, ref_date: date | None = None) -> WalletSnapshot:
        """Build or refresh the wallet snapshot."""
        d = ref_date or date.today()
        self._snapshot = WalletSnapshot(user=self.user, snapshot_date=d)
        return self._snapshot

    def get_context_for_query(self, query_type: str) -> str:
        """
        Produce a MINIMAL context string for the LLM based on query type.
        This is key to saving tokens — not every query needs the full state.
        """
        snap = self._snapshot or self.get_snapshot()

        if query_type == "which_card_to_use":
            # Only need current cards and spend categories
            return self._context_for_daily_use(snap)
        elif query_type == "next_card_recommendation":
            # Need full state: 5/24, goals, spend, history
            return snap.to_prompt_json()
        elif query_type == "bonus_tracking":
            # Only need active bonus chases
            return self._context_for_bonus_tracking(snap)
        elif query_type == "cancel_decision":
            # Need annual fees and card usage
            return self._context_for_cancel(snap)
        else:
            # Default: full context
            return snap.to_prompt_json()

    def _context_for_daily_use(self, snap: WalletSnapshot) -> str:
        import json
        data = {
            "active_cards": [
                {
                    "name": c.card_name,
                    "issuer": c.issuer.value,
                    "bonus_earned": c.bonus_earned,
                    "bonus_spend_remaining": c.bonus_spend_remaining()
                        if not c.bonus_earned else 0,
                }
                for c in self.user.held_cards if c.is_active
            ],
            "active_bonus_chases": snap.active_bonus_chases,
        }
        return json.dumps(data, indent=2)

    def _context_for_bonus_tracking(self, snap: WalletSnapshot) -> str:
        import json
        data = {
            "active_bonus_chases": snap.active_bonus_chases,
            "total_monthly_spend": self.user.total_monthly_spend,
        }
        return json.dumps(data, indent=2)

    def _context_for_cancel(self, snap: WalletSnapshot) -> str:
        import json
        data = {
            "upcoming_annual_fees": snap.upcoming_annual_fees,
            "current_cards": [
                {
                    "name": c.card_name,
                    "fee": c.annual_fee,
                    "opened": c.opened_date.isoformat(),
                    "months_held": c.months_since_opened(),
                }
                for c in self.user.held_cards if c.is_active
            ],
        }
        return json.dumps(data, indent=2)

    def simulate_apply(self, card_id: str, card_name: str,
                       issuer: CardIssuer, annual_fee: float,
                       min_spend: float, min_spend_months: int,
                       apply_date: date | None = None) -> HeldCard:
        """
        Simulate opening a new card — updates the user's state.
        Returns the new HeldCard.
        """
        d = apply_date or date.today()
        from datetime import timedelta

        bonus_deadline = date(
            d.year + (d.month + min_spend_months - 1) // 12,
            (d.month + min_spend_months - 1) % 12 + 1,
            min(d.day, 28),
        ) if min_spend > 0 else None

        fee_due = date(d.year + 1, d.month, min(d.day, 28))

        new_card = HeldCard(
            card_id=card_id,
            card_name=card_name,
            issuer=issuer,
            opened_date=d,
            annual_fee=annual_fee,
            bonus_earned=False,
            bonus_deadline=bonus_deadline,
            spend_toward_bonus=0.0,
            min_spend_required=min_spend,
            is_active=True,
            annual_fee_next_due=fee_due if annual_fee > 0 else None,
        )

        self.user.held_cards.append(new_card)
        # Refresh snapshot
        self.get_snapshot(d)
        return new_card


# ── Demo Profile Factory ──────────────────────────────────────────────

def create_demo_profile() -> UserProfile:
    """Create a realistic demo user profile for testing."""
    return UserProfile(
        name="Alex",
        user_type=UserType.STUDENT,
        credit_score=740,
        credit_history_years=3.5,
        monthly_spend={
            "dining": 300,
            "grocery": 250,
            "gas": 80,
            "travel": 150,
            "rent": 1200,
            "streaming": 30,
            "online_shopping": 200,
            "other": 150,
        },
        goal=GoalType.BOTH,
        held_cards=[
            HeldCard(
                card_id="discover_it",
                card_name="Discover it Cash Back",
                issuer=CardIssuer.DISCOVER,
                opened_date=date(2023, 6, 1),
                annual_fee=0,
                bonus_earned=True,
                is_active=True,
            ),
            HeldCard(
                card_id="bilt_mastercard",
                card_name="Bilt Mastercard",
                issuer=CardIssuer.WELLS_FARGO,
                opened_date=date(2024, 9, 1),
                annual_fee=0,
                bonus_earned=True,  # no SUB
                is_active=True,
            ),
        ],
        previously_held_card_ids=[],
    )
