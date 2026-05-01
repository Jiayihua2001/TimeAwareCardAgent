"""
simulator.py — Timeline Simulator & Decision Tree Visualizer

Builds a decision tree of possible card application paths over time.
Users can "scroll" through time to see:
  - What happens if they pick card A vs card B at each decision point
  - Cumulative EV at each node
  - Which constraints open/close over time (e.g., 5/24 slots freeing up)
  - Time-limited offers that expire soon (urgency signals)

This is the core differentiator: instead of just recommending ONE card,
we show the FULL decision landscape so users can make informed choices.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional
import json
import copy

from models import UserProfile, WalletSnapshot, HeldCard, CardIssuer
from rag_card_source import load_card_database, get_card_by_id, get_active_offers
from constraint_verifier import ConstraintVerifier, PlannedApplication, VerificationResult
from state_manager import StateManagerAgent


# ── Data Structures ───────────────────────────────────────────────────

@dataclass
class TimelineEvent:
    """A single event on the user's credit card timeline."""
    date: date
    event_type: str          # "apply", "bonus_deadline", "annual_fee", "offer_expires", "524_slot_opens"
    card_id: str
    card_name: str
    description: str
    urgency: str = "normal"  # "normal", "soon", "urgent"
    value_usd: float = 0.0

    def to_dict(self) -> dict:
        return {
            "date": self.date.isoformat(),
            "event_type": self.event_type,
            "card_id": self.card_id,
            "card_name": self.card_name,
            "description": self.description,
            "urgency": self.urgency,
            "value_usd": self.value_usd,
        }


@dataclass
class SimulationNode:
    """
    A node in the decision tree.
    Each node represents a point in time where the user can choose
    to apply for a card (or not).
    """
    month_offset: int                           # months from today (0 = now)
    card_applied: Optional[str] = None          # card_id if applied, None for root/pass
    card_name: Optional[str] = None
    cumulative_ev: float = 0.0                  # total EV accumulated to this point
    is_valid: bool = True                       # passes constraint checks
    violations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    chase_524_status: str = ""
    children: list[SimulationNode] = field(default_factory=list)
    snapshot_state: Optional[dict] = None       # serialized wallet state at this node

    def to_dict(self) -> dict:
        return {
            "month": self.month_offset,
            "card_applied": self.card_applied,
            "card_name": self.card_name,
            "cumulative_ev": round(self.cumulative_ev, 2),
            "is_valid": self.is_valid,
            "violations": self.violations,
            "warnings": self.warnings,
            "chase_524_status": self.chase_524_status,
            "children": [c.to_dict() for c in self.children],
        }


@dataclass
class SimulationResult:
    """Complete simulation output."""
    timeline_events: list[TimelineEvent]
    decision_tree: SimulationNode
    optimal_path: list[dict]         # best sequence of cards by EV
    time_sensitive_actions: list[dict]  # things to do NOW before offers expire
    summary: str

    def to_dict(self) -> dict:
        return {
            "timeline_events": [e.to_dict() for e in self.timeline_events],
            "decision_tree": self.decision_tree.to_dict(),
            "optimal_path": self.optimal_path,
            "time_sensitive_actions": self.time_sensitive_actions,
            "summary": self.summary,
        }


# ── Timeline Simulator ───────────────────────────────────────────────

class TimelineSimulator:
    """
    Simulates credit card application paths over a time horizon.

    Instead of just saying "apply for card X now", this shows:
    1. A timeline of upcoming events (offer expirations, fee dates, 5/24 openings)
    2. A decision tree: "if you pick card A now, then in month 3 you can pick B or C"
    3. The optimal path through the tree (highest cumulative EV)
    4. Time-sensitive actions (offers expiring soon, bonus deadlines)
    """

    def __init__(self, user: UserProfile, ref_date: date | None = None):
        self.user = user
        self.ref_date = ref_date or date.today()
        self.cards = load_card_database()

    def simulate(
        self,
        horizon_months: int = 12,
        max_apps: int = 4,
        top_k_per_step: int = 5,
        force_first_card_id: Optional[str] = None,
    ) -> SimulationResult:
        """
        Run the full simulation.

        Args:
            horizon_months: how many months into the future to simulate
            max_apps: max number of card applications in the plan
            top_k_per_step: how many card options to consider at each decision point
            force_first_card_id: if set, lock this card as the m+0 choice
                and let the simulator recommend what to do AFTER it (for
                "if I get this card today, what's next?" exploration).
        """
        # Step 1: Build timeline of upcoming events
        timeline = self._build_timeline(horizon_months)

        # Step 2: Build decision tree
        tree = self._build_decision_tree(
            horizon_months, max_apps, top_k_per_step,
            force_first_card_id=force_first_card_id,
        )

        # Step 3: Find optimal path through tree
        optimal = self._find_optimal_path(tree)

        # Step 4: Identify time-sensitive actions
        urgent = self._find_time_sensitive_actions(timeline)

        # Step 5: Generate summary
        summary = self._generate_summary(optimal, urgent, timeline)

        return SimulationResult(
            timeline_events=timeline,
            decision_tree=tree,
            optimal_path=optimal,
            time_sensitive_actions=urgent,
            summary=summary,
        )

    def _build_timeline(self, horizon_months: int) -> list[TimelineEvent]:
        """Build a chronological timeline of all upcoming events."""
        events = []
        end_date = date(
            self.ref_date.year + (self.ref_date.month + horizon_months - 1) // 12,
            (self.ref_date.month + horizon_months - 1) % 12 + 1,
            min(self.ref_date.day, 28),
        )

        # Offer expirations
        for card in self.cards:
            if card.offer_valid_to and card.is_offer_active(self.ref_date):
                if card.offer_valid_to <= end_date:
                    days_left = (card.offer_valid_to - self.ref_date).days
                    urgency = "urgent" if days_left < 30 else "soon" if days_left < 90 else "normal"
                    events.append(TimelineEvent(
                        date=card.offer_valid_to,
                        event_type="offer_expires",
                        card_id=card.card_id,
                        card_name=card.name,
                        description=f"{card.name} signup offer expires "
                                    f"(bonus worth ${card.signup_bonus_value_usd:,.0f})",
                        urgency=urgency,
                        value_usd=card.signup_bonus_value_usd,
                    ))

        # Bonus deadlines for held cards
        for held in self.user.held_cards:
            if held.bonus_deadline and not held.bonus_earned and held.is_active:
                if held.bonus_deadline <= end_date:
                    days_left = (held.bonus_deadline - self.ref_date).days
                    urgency = "urgent" if days_left < 30 else "soon" if days_left < 60 else "normal"
                    events.append(TimelineEvent(
                        date=held.bonus_deadline,
                        event_type="bonus_deadline",
                        card_id=held.card_id,
                        card_name=held.card_name,
                        description=f"Bonus deadline for {held.card_name} — "
                                    f"${held.bonus_spend_remaining():,.0f} spend remaining",
                        urgency=urgency,
                    ))

        # Annual fee dates
        for held in self.user.held_cards:
            if held.annual_fee_next_due and held.annual_fee > 0 and held.is_active:
                if held.annual_fee_next_due <= end_date:
                    days_left = (held.annual_fee_next_due - self.ref_date).days
                    urgency = "soon" if days_left < 60 else "normal"
                    events.append(TimelineEvent(
                        date=held.annual_fee_next_due,
                        event_type="annual_fee",
                        card_id=held.card_id,
                        card_name=held.card_name,
                        description=f"{held.card_name} annual fee ${held.annual_fee:.0f} due — "
                                    f"consider downgrade/cancel",
                        urgency=urgency,
                        value_usd=-held.annual_fee,
                    ))

        # 5/24 slots opening up (cards falling off the 24-month window)
        for held in self.user.held_cards:
            if held.counts_toward_524 and held.is_active:
                falls_off = date(
                    held.opened_date.year + 2,
                    held.opened_date.month,
                    min(held.opened_date.day, 28),
                )
                if self.ref_date < falls_off <= end_date:
                    events.append(TimelineEvent(
                        date=falls_off,
                        event_type="524_slot_opens",
                        card_id=held.card_id,
                        card_name=held.card_name,
                        description=f"{held.card_name} falls off 5/24 — new Chase slot opens",
                        urgency="normal",
                    ))

        events.sort(key=lambda e: e.date)
        return events

    def _build_decision_tree(
        self,
        horizon_months: int,
        max_apps: int,
        top_k: int,
        force_first_card_id: Optional[str] = None,
    ) -> SimulationNode:
        """
        Build a decision tree of possible card application sequences.

        At each step, we consider the top-k cards by first-year EV that
        pass constraint checks, then recurse.

        When `force_first_card_id` is provided, the m+0 slot is locked
        to that card and the tree explores what to do AFTER it.
        """
        root = SimulationNode(month_offset=0)

        # Build initial snapshot
        state_mgr = StateManagerAgent(copy.deepcopy(self.user))
        snapshot = state_mgr.get_snapshot(self.ref_date)
        root.chase_524_status = snapshot.chase_524_status

        self._expand_node(
            node=root,
            user=copy.deepcopy(self.user),
            ref_date=self.ref_date,
            depth=0,
            max_depth=max_apps,
            horizon_months=horizon_months,
            top_k=top_k,
            applied_so_far=[],
            force_first_card_id=force_first_card_id,
        )

        return root

    def _expand_node(
        self,
        node: SimulationNode,
        user: UserProfile,
        ref_date: date,
        depth: int,
        max_depth: int,
        horizon_months: int,
        top_k: int,
        applied_so_far: list[str],
        force_first_card_id: Optional[str] = None,
    ):
        """Recursively expand a decision tree node."""
        if depth >= max_depth:
            return

        # Decide which months to consider for the next application
        # Space out by at least 3 months (for min spend completion)
        if depth == 0:
            candidate_months = [0]
        else:
            last_month = node.month_offset
            candidate_months = [last_month + 3, last_month + 4]
            candidate_months = [m for m in candidate_months if m < horizon_months]

        if not candidate_months:
            return

        for apply_month in candidate_months:
            # Calculate the apply date
            apply_date = date(
                ref_date.year + (ref_date.month + apply_month - 1) // 12,
                (ref_date.month + apply_month - 1) % 12 + 1,
                min(ref_date.day, 28),
            )

            # Get active offers at this date
            active_cards = get_active_offers(apply_date)

            # Filter out already-applied cards
            active_cards = [c for c in active_cards if c.card_id not in applied_so_far]
            # Filter out cards already held
            held_ids = {h.card_id for h in user.held_cards if h.is_active}
            active_cards = [c for c in active_cards if c.card_id not in held_ids]
            # Filter to cards with signup bonuses
            active_cards = [c for c in active_cards if c.signup_bonus_value_usd > 0]
            # Filter out business cards when the user has no business — same
            # rule /rank applies. Without this the simulator suggests an
            # all-business application sequence to W-2-only users.
            if not getattr(user, "has_business", False):
                def _is_biz(c):
                    n = (c.name or "").lower()
                    return ("business" in c.tags) or ("_business" in c.card_id) or (" business" in n) or n.startswith("business ")
                active_cards = [c for c in active_cards if not _is_biz(c)]

            # When the caller pinned the first card, replace the m+0 card
            # set with just that one. Everything after stays EV-driven.
            # If the pinned card isn't in active_cards (e.g. filtered by
            # get_active_offers), fetch it directly from the full catalog
            # so the pin never silently yields an empty plan.
            if depth == 0 and force_first_card_id:
                matched = [c for c in active_cards if c.card_id == force_first_card_id]
                if not matched:
                    # Fall back: pull the pinned card from the full DB even
                    # if get_active_offers filtered it out.
                    for c in self.cards:
                        if c.card_id == force_first_card_id and c.signup_bonus_value_usd > 0:
                            matched = [c]
                            break
                active_cards = matched

            # Build snapshot for constraint checking
            sim_user = copy.deepcopy(user)
            state_mgr = StateManagerAgent(sim_user)
            snapshot = state_mgr.get_snapshot(apply_date)
            verifier = ConstraintVerifier(snapshot)

            # Score and rank candidates
            scored = []
            for card in active_cards:
                result = verifier.verify_single_card(card.card_id)
                ev = card.net_first_year_value(user.monthly_spend)
                scored.append((card, result, ev))

            # Sort by EV, take top k
            scored.sort(key=lambda x: x[2], reverse=True)
            top_cards = scored[:top_k]

            for card, result, ev in top_cards:
                child = SimulationNode(
                    month_offset=apply_month,
                    card_applied=card.card_id,
                    card_name=card.name,
                    cumulative_ev=node.cumulative_ev + ev if result.is_valid else node.cumulative_ev,
                    is_valid=result.is_valid,
                    violations=[v.message for v in result.violations],
                    warnings=[w.message for w in result.warnings],
                    chase_524_status=snapshot.chase_524_status,
                )
                node.children.append(child)

                # Recurse only for valid paths
                if result.is_valid:
                    # Simulate applying this card
                    next_user = copy.deepcopy(user)
                    next_user.held_cards.append(HeldCard(
                        card_id=card.card_id,
                        card_name=card.name,
                        issuer=card.issuer,
                        opened_date=apply_date,
                        annual_fee=card.annual_fee,
                        bonus_earned=False,
                        is_active=True,
                        counts_toward_524=card.counts_toward_524,
                    ))

                    self._expand_node(
                        node=child,
                        user=next_user,
                        ref_date=ref_date,
                        depth=depth + 1,
                        max_depth=max_depth,
                        horizon_months=horizon_months,
                        top_k=top_k,
                        applied_so_far=applied_so_far + [card.card_id],
                        force_first_card_id=None,  # only pin at depth 0
                    )

    def _find_optimal_path(self, root: SimulationNode) -> list[dict]:
        """Find the path through the tree with the highest cumulative EV."""
        best_path = []
        best_ev = 0.0

        def dfs(node: SimulationNode, path: list[dict]):
            nonlocal best_path, best_ev

            current_path = path.copy()
            if node.card_applied and node.is_valid:
                current_path.append({
                    "month": node.month_offset,
                    "card_id": node.card_applied,
                    "card_name": node.card_name,
                    "cumulative_ev": round(node.cumulative_ev, 2),
                })

            if not node.children or not any(c.is_valid for c in node.children):
                # Leaf or no valid children
                ev = node.cumulative_ev if node.is_valid else 0
                if current_path and ev > best_ev:
                    best_ev = ev
                    best_path = current_path
                return

            for child in node.children:
                if child.is_valid:
                    dfs(child, current_path)

        dfs(root, [])
        return best_path

    def _find_time_sensitive_actions(self, timeline: list[TimelineEvent]) -> list[dict]:
        """Identify actions the user should take NOW based on urgency."""
        urgent = []
        for event in timeline:
            if event.urgency in ("urgent", "soon"):
                days_left = (event.date - self.ref_date).days
                urgent.append({
                    "action": event.description,
                    "deadline": event.date.isoformat(),
                    "days_left": days_left,
                    "urgency": event.urgency,
                    "card_id": event.card_id,
                    "type": event.event_type,
                })
        return urgent

    def _generate_summary(
        self,
        optimal_path: list[dict],
        urgent_actions: list[dict],
        timeline: list[TimelineEvent],
    ) -> str:
        """Generate a human-readable summary of the simulation."""
        lines = []

        if urgent_actions:
            lines.append("TIME-SENSITIVE ACTIONS:")
            for action in urgent_actions:
                icon = "!!!" if action["urgency"] == "urgent" else ">>"
                lines.append(f"  {icon} {action['action']} ({action['days_left']} days left)")
            lines.append("")

        if optimal_path:
            lines.append("OPTIMAL APPLICATION PATH:")
            total_ev = optimal_path[-1]["cumulative_ev"] if optimal_path else 0
            for step in optimal_path:
                lines.append(
                    f"  Month {step['month']}: Apply for {step['card_name']} "
                    f"(cumulative EV: ${step['cumulative_ev']:,.0f})"
                )
            lines.append(f"\n  Total first-year EV: ${total_ev:,.0f}")
        else:
            lines.append("No valid application paths found within the simulation horizon.")

        expiring = [e for e in timeline if e.event_type == "offer_expires"]
        if expiring:
            lines.append(f"\n  {len(expiring)} offer(s) expiring within the horizon — "
                         "consider applying before they expire.")

        return "\n".join(lines)

    def get_snapshot_at_month(self, month_offset: int, applied_cards: list[str] = None) -> dict:
        """
        Get the user's wallet state at a future month, optionally after applying cards.
        Useful for the time-scroller UI.
        """
        sim_user = copy.deepcopy(self.user)
        future_date = date(
            self.ref_date.year + (self.ref_date.month + month_offset - 1) // 12,
            (self.ref_date.month + month_offset - 1) % 12 + 1,
            min(self.ref_date.day, 28),
        )

        # Simulate applying cards
        if applied_cards:
            for card_id in applied_cards:
                card = get_card_by_id(card_id)
                if card:
                    sim_user.held_cards.append(HeldCard(
                        card_id=card.card_id,
                        card_name=card.name,
                        issuer=card.issuer,
                        opened_date=self.ref_date,  # assume applied today
                        annual_fee=card.annual_fee,
                        bonus_earned=False,
                        is_active=True,
                        counts_toward_524=card.counts_toward_524,
                    ))

        state_mgr = StateManagerAgent(sim_user)
        snapshot = state_mgr.get_snapshot(future_date)

        return {
            "month_offset": month_offset,
            "date": future_date.isoformat(),
            "chase_524_status": snapshot.chase_524_status,
            "active_bonus_chases": snapshot.active_bonus_chases,
            "upcoming_annual_fees": snapshot.upcoming_annual_fees,
            "num_cards": len([c for c in sim_user.held_cards if c.is_active]),
            "active_offers": len(get_active_offers(future_date)),
        }


def print_decision_tree(node: SimulationNode, indent: int = 0):
    """Pretty-print the decision tree for CLI output."""
    prefix = "  " * indent
    if node.card_applied:
        status = "+" if node.is_valid else "X"
        ev_str = f"${node.cumulative_ev:,.0f}" if node.is_valid else "BLOCKED"
        print(f"{prefix}[{status}] Month {node.month_offset}: {node.card_name} "
              f"(EV: {ev_str}) [{node.chase_524_status}]")
        if node.violations:
            for v in node.violations:
                print(f"{prefix}    !!! {v}")
        if node.warnings:
            for w in node.warnings:
                print(f"{prefix}    >> {w}")
    else:
        print(f"{prefix}[ROOT] Today — {node.chase_524_status}")

    for child in node.children:
        print_decision_tree(child, indent + 1)
