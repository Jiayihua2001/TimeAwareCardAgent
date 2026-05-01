"""
reminder_agent.py — Cancellation & Reminder Agent

Handles the lifecycle management that the other agents don't cover:
  - Annual fee reminders (cancel/downgrade before fee posts)
  - Signup bonus deadline tracking
  - Offer expiration alerts
  - Downgrade path suggestions (e.g., CSP → CFF after year 1)
  - Retention offer timing

This fills the gap of post-application card management.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from models import UserProfile, WalletSnapshot, HeldCard, CardIssuer
from rag_card_source import get_card_by_id


# ── Reminder Types ────────────────────────────────────────────────────

@dataclass
class Reminder:
    """A single reminder/action item for the user."""
    reminder_type: str      # "cancel", "downgrade", "bonus_deadline", "retention_call",
                            # "offer_expiring", "fee_posting"
    card_id: str
    card_name: str
    deadline: date
    days_left: int
    urgency: str            # "urgent" (<7 days), "soon" (<30 days), "upcoming" (<90 days)
    action: str             # what the user should do
    details: str            # why and additional context
    potential_savings: float = 0.0  # $ saved if user acts

    def to_dict(self) -> dict:
        return {
            "type": self.reminder_type,
            "card_id": self.card_id,
            "card_name": self.card_name,
            "deadline": self.deadline.isoformat(),
            "days_left": self.days_left,
            "urgency": self.urgency,
            "action": self.action,
            "details": self.details,
            "potential_savings": self.potential_savings,
        }


# ── Known Downgrade Paths ────────────────────────────────────────────
# Maps card_id to list of no-AF downgrade targets

DOWNGRADE_PATHS = {
    "chase_sapphire_preferred": [
        ("chase_freedom_unlimited", "Chase Freedom Unlimited — no AF, keeps UR points"),
    ],
    "chase_sapphire_reserve": [
        ("chase_sapphire_preferred", "Chase Sapphire Preferred — $95 AF, keep Sapphire benefits"),
        ("chase_freedom_unlimited", "Chase Freedom Unlimited — no AF, keeps UR points"),
    ],
    "amex_gold": [
        ("amex_green", "Amex Green — lower AF ($150), retains MR"),
    ],
    "amex_platinum": [
        ("amex_gold", "Amex Gold — $250 AF, strong dining/grocery"),
        ("amex_green", "Amex Green — $150 AF, basic MR"),
    ],
    "amex_blue_cash_preferred": [
        ("amex_blue_cash_everyday", "Amex Blue Cash Everyday — no AF, lower cashback"),
    ],
    "citi_strata_premier": [
        ("citi_custom_cash", "Citi Custom Cash — no AF, 5x top category"),
        ("citi_double_cash", "Citi Double Cash — no AF, 2% on everything"),
    ],
    "capital_one_venture_x": [
        ("capital_one_venture_one", "Capital One VentureOne — no AF, 1.25x miles"),
    ],
    "us_bank_altitude_connect": [
        ("us_bank_altitude_go", "US Bank Altitude Go — no AF, 4x dining"),
    ],
}


# ── Reminder Agent ────────────────────────────────────────────────────

class ReminderAgent:
    """
    Generates reminders for card lifecycle management.

    Scans the user's held cards and produces actionable reminders for:
    1. Annual fees about to post (30-90 day warning)
    2. Signup bonus deadlines approaching
    3. Retention offer call timing (after 1 year)
    4. Downgrade suggestions before annual fee
    5. Cards worth canceling (negative value)
    """

    def __init__(self, user: UserProfile, ref_date: date | None = None):
        self.user = user
        self.ref_date = ref_date or date.today()

    def generate_reminders(self) -> list[Reminder]:
        """Generate all active reminders sorted by urgency."""
        reminders = []
        reminders.extend(self._check_annual_fees())
        reminders.extend(self._check_bonus_deadlines())
        reminders.extend(self._check_retention_timing())
        reminders.extend(self._check_card_value())

        # Sort: urgent first, then by days_left
        urgency_order = {"urgent": 0, "soon": 1, "upcoming": 2}
        reminders.sort(key=lambda r: (urgency_order.get(r.urgency, 3), r.days_left))
        return reminders

    def _check_annual_fees(self) -> list[Reminder]:
        """Check for upcoming annual fees and suggest cancel/downgrade."""
        reminders = []
        for held in self.user.held_cards:
            if not held.is_active or held.annual_fee <= 0:
                continue
            if not held.annual_fee_next_due:
                continue

            days_left = (held.annual_fee_next_due - self.ref_date).days
            if days_left < 0 or days_left > 90:
                continue

            urgency = "urgent" if days_left < 7 else "soon" if days_left < 30 else "upcoming"

            # Check for downgrade paths
            downgrades = DOWNGRADE_PATHS.get(held.card_id, [])
            if downgrades:
                downgrade_str = " | ".join(f"{name}" for _, name in downgrades)
                action = (f"Call to cancel or downgrade {held.card_name} before "
                          f"${held.annual_fee:.0f} annual fee posts")
                details = (f"Annual fee of ${held.annual_fee:.0f} posts on "
                           f"{held.annual_fee_next_due.isoformat()}. "
                           f"Downgrade options: {downgrade_str}. "
                           f"Call the number on the back of the card — ask for retention "
                           f"offer first, then downgrade if no good offer.")
            else:
                action = (f"Decide whether to keep {held.card_name} "
                          f"(${held.annual_fee:.0f} AF coming)")
                details = (f"Annual fee of ${held.annual_fee:.0f} posts on "
                           f"{held.annual_fee_next_due.isoformat()}. "
                           f"No known downgrade path — cancel if value doesn't justify fee.")

            reminders.append(Reminder(
                reminder_type="fee_posting",
                card_id=held.card_id,
                card_name=held.card_name,
                deadline=held.annual_fee_next_due,
                days_left=days_left,
                urgency=urgency,
                action=action,
                details=details,
                potential_savings=held.annual_fee,
            ))

        return reminders

    def _check_bonus_deadlines(self) -> list[Reminder]:
        """Check for signup bonus deadlines approaching."""
        reminders = []
        for held in self.user.held_cards:
            if not held.is_active or held.bonus_earned:
                continue
            if not held.bonus_deadline:
                continue

            days_left = (held.bonus_deadline - self.ref_date).days
            if days_left < 0 or days_left > 90:
                continue

            remaining_spend = held.bonus_spend_remaining()
            if remaining_spend <= 0:
                continue

            urgency = "urgent" if days_left < 14 else "soon" if days_left < 30 else "upcoming"

            # Calculate required monthly spend
            months_left = max(1, days_left // 30)
            monthly_needed = remaining_spend / months_left

            action = (f"Hit ${remaining_spend:,.0f} more spend on {held.card_name} "
                      f"before bonus deadline")
            details = (f"You need ${remaining_spend:,.0f} more spend by "
                       f"{held.bonus_deadline.isoformat()} ({days_left} days). "
                       f"That's ~${monthly_needed:,.0f}/month. "
                       f"Consider prepaying bills, buying gift cards for planned "
                       f"purchases, or paying rent if possible.")

            # Estimate bonus value from database
            card_info = get_card_by_id(held.card_id)
            bonus_value = card_info.signup_bonus_value_usd if card_info else 0

            reminders.append(Reminder(
                reminder_type="bonus_deadline",
                card_id=held.card_id,
                card_name=held.card_name,
                deadline=held.bonus_deadline,
                days_left=days_left,
                urgency=urgency,
                action=action,
                details=details,
                potential_savings=bonus_value,
            ))

        return reminders

    def _check_retention_timing(self) -> list[Reminder]:
        """
        Suggest calling for retention offer around the 11-month mark.
        Best to call 1-2 months before annual fee posts.
        """
        reminders = []
        for held in self.user.held_cards:
            if not held.is_active or held.annual_fee <= 0:
                continue

            months_held = held.months_since_opened(self.ref_date)

            # Suggest retention call around month 11 (before year 1 fee)
            # or any year anniversary minus 1-2 months
            if months_held >= 10 and months_held <= 13:
                ideal_call_date = date(
                    held.opened_date.year + 1,
                    held.opened_date.month,
                    min(held.opened_date.day, 28),
                ) - timedelta(days=30)

                days_until = (ideal_call_date - self.ref_date).days
                if -14 <= days_until <= 45:
                    urgency = "soon" if days_until < 14 else "upcoming"

                    action = f"Call for retention offer on {held.card_name}"
                    details = (f"You've had this card for ~{months_held} months. "
                               f"Call the number on the back and say you're considering "
                               f"canceling. They may offer statement credits or bonus "
                               f"points to keep you. Common retention offers: "
                               f"$50-$150 statement credit or bonus points.")

                    reminders.append(Reminder(
                        reminder_type="retention_call",
                        card_id=held.card_id,
                        card_name=held.card_name,
                        deadline=ideal_call_date,
                        days_left=max(0, days_until),
                        urgency=urgency,
                        action=action,
                        details=details,
                        potential_savings=min(held.annual_fee, 150),  # typical retention value
                    ))

        return reminders

    def _check_card_value(self) -> list[Reminder]:
        """
        Flag cards where the annual fee exceeds the value received.
        Only check cards held for 1+ years (give them time to prove value).
        """
        reminders = []
        for held in self.user.held_cards:
            if not held.is_active or held.annual_fee <= 0:
                continue

            months_held = held.months_since_opened(self.ref_date)
            if months_held < 12:
                continue  # too early to judge

            card_info = get_card_by_id(held.card_id)
            if not card_info:
                continue

            # Estimate ongoing annual value (without signup bonus)
            yearly_earnings = 0
            for cat, amount in self.user.monthly_spend.items():
                mult = card_info.category_multipliers.get(cat, card_info.base_rate)
                yearly_earnings += amount * 12 * mult * (card_info.point_value_cpp / 100)

            net_value = yearly_earnings - held.annual_fee

            if net_value < 0:
                downgrades = DOWNGRADE_PATHS.get(held.card_id, [])
                downgrade_hint = ""
                if downgrades:
                    downgrade_hint = f" Downgrade options: {downgrades[0][1]}."

                reminders.append(Reminder(
                    reminder_type="cancel",
                    card_id=held.card_id,
                    card_name=held.card_name,
                    deadline=held.annual_fee_next_due or self.ref_date,
                    days_left=999,  # not urgent per se
                    urgency="upcoming",
                    action=f"Consider canceling/downgrading {held.card_name}",
                    details=(f"Estimated annual value: ${yearly_earnings:,.0f} vs "
                             f"annual fee: ${held.annual_fee:.0f} "
                             f"(net: ${net_value:,.0f}).{downgrade_hint}"),
                    potential_savings=held.annual_fee,
                ))

        return reminders

    def get_reminders_summary(self) -> str:
        """Get a formatted string summary of all reminders."""
        reminders = self.generate_reminders()
        if not reminders:
            return "No upcoming reminders. All cards are in good standing."

        lines = [f"REMINDERS ({len(reminders)} active):\n"]
        for r in reminders:
            icon = {"urgent": "!!!", "soon": ">>", "upcoming": "--"}.get(r.urgency, "--")
            lines.append(f"  {icon} [{r.reminder_type.upper()}] {r.action}")
            lines.append(f"      Deadline: {r.deadline.isoformat()} ({r.days_left} days)")
            if r.potential_savings > 0:
                lines.append(f"      Value at stake: ${r.potential_savings:,.0f}")
            lines.append(f"      {r.details}")
            lines.append("")

        return "\n".join(lines)
