"""
constraint_verifier.py — Deterministic Symbolic Constraint Engine

This is the CORE neuro-symbolic component. The LLM proposes plans,
but this module makes the final decision by enforcing hard banking rules.

Zero LLM involvement — pure Python logic.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional
from models import WalletSnapshot, CardIssuer, HeldCard
from rag_card_source import get_card_by_id, CreditCard


# ── Violation Report ───────────────────────────────────────────────────

@dataclass
class RuleViolation:
    """A single rule violation found in a proposed plan."""
    rule_name: str
    severity: str   # "HARD" = must reject, "SOFT" = warning
    card_id: str
    message: str
    month: int       # which month in the plan this violation occurs


@dataclass
class VerificationResult:
    """Result of verifying a proposed application sequence."""
    is_valid: bool
    violations: list[RuleViolation] = field(default_factory=list)
    warnings: list[RuleViolation] = field(default_factory=list)
    net_ev: float = 0.0
    details: dict = field(default_factory=dict)

    def summary(self) -> str:
        status = "VALID" if self.is_valid else "REJECTED"
        lines = [f"[{status}] Net EV: ${self.net_ev:,.0f}"]
        for v in self.violations:
            lines.append(f"  HARD VIOLATION (month {v.month}): {v.rule_name} — {v.message}")
        for w in self.warnings:
            lines.append(f"  WARNING (month {w.month}): {w.rule_name} — {w.message}")
        return "\n".join(lines)


# ── Proposed Plan Format ───────────────────────────────────────────────

@dataclass
class PlannedApplication:
    """A single card application in a proposed sequence."""
    card_id: str
    apply_month: int         # month offset from now (0 = this month)
    rationale: str = ""      # LLM's reasoning (for display only)


# ── The Verifier ───────────────────────────────────────────────────────

class ConstraintVerifier:
    """
    Deterministic constraint engine that validates proposed card
    application sequences against banking rules.

    Rules implemented:
    1. Chase 5/24 — Cannot be approved for Chase cards with 5+ new
       accounts in past 24 months.
    2. Citi 8/65 — Max 1 Citi app per 8 days, max 2 per 65 days.
    3. Amex Lifetime Language — Cannot get signup bonus on Amex card
       you've previously held.
    4. One Sapphire Rule — Cannot hold both CSP and CSR simultaneously
       (or get bonus if held one in past 48 months).
    5. Minimum Spend Feasibility — Can the user realistically hit
       the required spend given their monthly income?
    6. Credit Score Floor — Card requires minimum score.
    7. Velocity — Don't apply for too many cards too quickly.
    """

    def __init__(self, snapshot: WalletSnapshot):
        self.snapshot = snapshot
        self.user = snapshot.user
        self.today = snapshot.snapshot_date

    def verify_sequence(
        self, plan: list[PlannedApplication]
    ) -> VerificationResult:
        """
        Verify an entire application sequence.
        Simulates the user's state forward in time, checking each
        application against all rules.
        """
        violations = []
        warnings = []

        # Simulate forward state
        simulated_524_count = self.snapshot.cards_opened_last_24_months
        simulated_held_ids = [c.card_id for c in self.user.held_cards if c.is_active]
        simulated_prev_ids = list(self.user.previously_held_card_ids)
        citi_app_dates: list[int] = []  # month offsets of Citi applications
        active_min_spends: list[dict] = []  # track concurrent min spend obligations

        # Sort by apply month
        sorted_plan = sorted(plan, key=lambda p: p.apply_month)

        for app in sorted_plan:
            card = get_card_by_id(app.card_id)
            if card is None:
                violations.append(RuleViolation(
                    rule_name="UNKNOWN_CARD",
                    severity="HARD",
                    card_id=app.card_id,
                    message=f"Card ID '{app.card_id}' not found in database.",
                    month=app.apply_month,
                ))
                continue

            # ── Rule 1: Chase 5/24 ─────────────────────────────────
            if card.issuer == CardIssuer.CHASE and card.counts_toward_524:
                # Count how many cards in the plan before/at this one add to 5/24
                plan_adds = sum(
                    1 for p in sorted_plan
                    if p.apply_month <= app.apply_month
                    and p.card_id != app.card_id
                    and get_card_by_id(p.card_id)
                    and get_card_by_id(p.card_id).counts_toward_524
                )
                projected_524 = simulated_524_count + plan_adds
                if projected_524 >= 5:
                    violations.append(RuleViolation(
                        rule_name="CHASE_5/24",
                        severity="HARD",
                        card_id=app.card_id,
                        message=f"Projected {projected_524}/24 at month {app.apply_month}. "
                                f"Chase will auto-reject.",
                        month=app.apply_month,
                    ))

            # ── Rule 2: Citi 8/65 ──────────────────────────────────
            if card.issuer == CardIssuer.CITI:
                for prev_month in citi_app_dates:
                    day_gap = (app.apply_month - prev_month) * 30  # approximate
                    if day_gap < 8:
                        violations.append(RuleViolation(
                            rule_name="CITI_8_DAY",
                            severity="HARD",
                            card_id=app.card_id,
                            message=f"Only ~{day_gap} days since last Citi app. "
                                    f"Need 8+ days between Citi applications.",
                            month=app.apply_month,
                        ))
                # 65-day rule: max 2 Citi apps in 65 days
                recent_citi = [
                    m for m in citi_app_dates
                    if (app.apply_month - m) * 30 <= 65
                ]
                if len(recent_citi) >= 2:
                    violations.append(RuleViolation(
                        rule_name="CITI_65_DAY",
                        severity="HARD",
                        card_id=app.card_id,
                        message=f"Already {len(recent_citi)} Citi apps in last ~65 days. Max is 2.",
                        month=app.apply_month,
                    ))
                citi_app_dates.append(app.apply_month)

            # ── Rule 3: Amex Lifetime Language ─────────────────────
            if card.issuer == CardIssuer.AMEX and card.has_lifetime_language:
                if app.card_id in simulated_prev_ids or app.card_id in simulated_held_ids:
                    violations.append(RuleViolation(
                        rule_name="AMEX_LIFETIME",
                        severity="HARD",
                        card_id=app.card_id,
                        message=f"User has previously held {card.name}. "
                                f"Amex lifetime language blocks signup bonus.",
                        month=app.apply_month,
                    ))

            # ── Rule 3b: Marriott Family Cross-Restriction ────────
            # Marriott has complex rules between Chase and Amex. The
            # simplification we enforce: if user holds or received bonus
            # on ANY Marriott-family card, block welcome bonus on another
            # one. Real rules are more nuanced (e.g. personal-to-business
            # is sometimes OK) but this prevents the most common bad rec.
            MARRIOTT_FAMILY = {
                "chase_marriott_boundless", "chase_marriott_bold",
                "chase_marriott_business", "chase_marriott_premier",
                "amex_marriott_brilliant", "amex_marriott_bevy",
                "amex_marriott_business",
            }
            if app.card_id in MARRIOTT_FAMILY:
                held_marriott = (set(simulated_held_ids) | set(simulated_prev_ids)) & MARRIOTT_FAMILY
                held_marriott.discard(app.card_id)
                if held_marriott:
                    # Check if any were opened within the last 24 months
                    recently_held = False
                    for held in self.user.held_cards:
                        if held.card_id in held_marriott and held.months_since_opened(self.today) < 24:
                            recently_held = True
                            break
                    if recently_held or any(pid in held_marriott for pid in simulated_prev_ids):
                        warnings.append(RuleViolation(
                            rule_name="MARRIOTT_CROSS_FAMILY",
                            severity="SOFT",
                            card_id=app.card_id,
                            message=f"User holds/held {', '.join(held_marriott)}. "
                                    f"Marriott cross-family rules may block welcome bonus — verify eligibility before applying.",
                            month=app.apply_month,
                        ))

            # ── Rule 3c: Capital One Venture Family ────────────────
            # Cap One permits multiple travel cards but you can only
            # receive a welcome bonus on one every 48 months per family.
            CAPONE_VENTURE_FAMILY = {
                "capital_one_venture", "capital_one_venture_x",
                "capital_one_venture_rewards", "capital_one_business_venture_x",
            }
            if app.card_id in CAPONE_VENTURE_FAMILY:
                for held in self.user.held_cards:
                    if held.card_id in CAPONE_VENTURE_FAMILY and held.card_id != app.card_id:
                        if held.months_since_opened(self.today) < 48:
                            warnings.append(RuleViolation(
                                rule_name="CAPONE_VENTURE_48_MONTH",
                                severity="SOFT",
                                card_id=app.card_id,
                                message=f"Holds {held.card_name} opened "
                                        f"{held.months_since_opened(self.today)} months ago. "
                                        f"Cap One Venture-family bonus eligibility may be restricted within 48 months.",
                                month=app.apply_month,
                            ))

            # ── Rule 4: One Sapphire Rule ──────────────────────────
            sapphire_ids = {"chase_sapphire_preferred", "chase_sapphire_reserve"}
            if app.card_id in sapphire_ids:
                other_sapphire = sapphire_ids - {app.card_id}
                if other_sapphire & set(simulated_held_ids):
                    violations.append(RuleViolation(
                        rule_name="ONE_SAPPHIRE",
                        severity="HARD",
                        card_id=app.card_id,
                        message="Cannot hold both Sapphire Preferred and Reserve. "
                                "Must downgrade/cancel the other first.",
                        month=app.apply_month,
                    ))
                # 48-month rule for sapphire bonus
                for held in self.user.held_cards:
                    if held.card_id in sapphire_ids:
                        months_ago = held.months_since_opened(self.today)
                        if months_ago < 48:
                            violations.append(RuleViolation(
                                rule_name="SAPPHIRE_48_MONTH",
                                severity="HARD",
                                card_id=app.card_id,
                                message=f"Opened {held.card_name} {months_ago} months ago. "
                                        f"Need 48+ months for Sapphire bonus eligibility.",
                                month=app.apply_month,
                            ))

            # ── Rule 5: Min Spend Feasibility ──────────────────────
            if card.min_spend > 0:
                monthly_budget = self.user.total_monthly_spend
                # Check concurrent min spend obligations
                concurrent_spend = sum(
                    ms["remaining"] for ms in active_min_spends
                    if ms["deadline_month"] >= app.apply_month
                )
                available_monthly = monthly_budget  # total monthly spend
                total_needed = card.min_spend + concurrent_spend
                months_available = card.min_spend_months
                # Min-spend feasibility is a SOFT signal, not a HARD filter.
                # Only 5/24-type rules (lifetime language, issuer velocity, cross-family)
                # should hard-filter a card. Min-spend just gets flagged with varying
                # severity so the user can decide — maybe they have an upcoming large
                # purchase or prepaid subscription renewal we don't know about.
                capacity = available_monthly * months_available
                if capacity > 0 and card.min_spend * 0.9 > capacity:
                    warnings.append(RuleViolation(
                        rule_name="MIN_SPEND_LIKELY_INFEASIBLE",
                        severity="SOFT",
                        card_id=app.card_id,
                        message=f"Need ${card.min_spend:,} in {months_available}mo but "
                                f"your monthly spend is ~${monthly_budget:,.0f} "
                                f"(${capacity:,.0f} total capacity). Likely cannot hit "
                                f"min spend without a large planned purchase.",
                        month=app.apply_month,
                    ))
                elif card.min_spend > available_monthly * months_available * 0.8:
                    warnings.append(RuleViolation(
                        rule_name="MIN_SPEND_TIGHT",
                        severity="SOFT",
                        card_id=app.card_id,
                        message=f"Min spend ${card.min_spend:,} in {months_available}mo is tight "
                                f"with ~${monthly_budget:,.0f}/mo budget.",
                        month=app.apply_month,
                    ))

                active_min_spends.append({
                    "card_id": app.card_id,
                    "remaining": card.min_spend,
                    "deadline_month": app.apply_month + months_available,
                })

            # ── Rule 6: Credit Score ───────────────────────────────
            if self.user.credit_score < card.credit_score_min:
                warnings.append(RuleViolation(
                    rule_name="CREDIT_SCORE_LOW",
                    severity="SOFT",
                    card_id=app.card_id,
                    message=f"Score {self.user.credit_score} is below "
                            f"recommended {card.credit_score_min} for {card.name}.",
                    month=app.apply_month,
                ))

            # ── Rule 7: Velocity Warning ───────────────────────────
            apps_same_quarter = sum(
                1 for p in sorted_plan
                if abs(p.apply_month - app.apply_month) <= 3
                and p.card_id != app.card_id
            )
            if apps_same_quarter >= 3:
                warnings.append(RuleViolation(
                    rule_name="HIGH_VELOCITY",
                    severity="SOFT",
                    card_id=app.card_id,
                    message=f"{apps_same_quarter + 1} apps within 3 months — "
                            f"may trigger issuer scrutiny.",
                    month=app.apply_month,
                ))

            # ── Rule 8: Offer Expiration ───────────────────────────
            apply_date = date(
                self.today.year + (self.today.month + app.apply_month - 1) // 12,
                (self.today.month + app.apply_month - 1) % 12 + 1,
                min(self.today.day, 28),
            )
            if not card.is_offer_active(apply_date):
                violations.append(RuleViolation(
                    rule_name="OFFER_EXPIRED",
                    severity="HARD",
                    card_id=app.card_id,
                    message=f"Signup offer for {card.name} will not be active "
                            f"on {apply_date.isoformat()}.",
                    month=app.apply_month,
                ))

            # Update simulated state
            if card.counts_toward_524:
                simulated_held_ids.append(app.card_id)
            simulated_prev_ids.append(app.card_id)

        # ── Calculate EV ───────────────────────────────────────────
        total_ev = self._calculate_sequence_ev(sorted_plan)

        hard_violations = [v for v in violations if v.severity == "HARD"]
        is_valid = len(hard_violations) == 0

        return VerificationResult(
            is_valid=is_valid,
            violations=hard_violations,
            warnings=warnings,
            net_ev=total_ev,
            details={
                "num_cards": len(sorted_plan),
                "timeline_months": sorted_plan[-1].apply_month if sorted_plan else 0,
                "cards": [p.card_id for p in sorted_plan],
            },
        )

    def _calculate_sequence_ev(self, plan: list[PlannedApplication]) -> float:
        """Calculate the total expected value of a valid sequence."""
        total_ev = 0.0
        for app in plan:
            card = get_card_by_id(app.card_id)
            if card is None:
                continue
            # First-year value
            first_year = card.net_first_year_value(self.user.monthly_spend)
            # Discount future value slightly (opportunity cost of waiting)
            discount = 1.0 / (1 + 0.005 * app.apply_month)  # 0.5% per month
            total_ev += first_year * discount
        return total_ev

    def verify_single_card(self, card_id: str) -> VerificationResult:
        """Convenience: verify applying for a single card right now."""
        return self.verify_sequence([PlannedApplication(card_id=card_id, apply_month=0)])
