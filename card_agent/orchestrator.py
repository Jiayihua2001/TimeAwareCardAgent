"""
orchestrator.py — Main Pipeline Orchestrator

Wires together all agents into the complete agentic loop:

    User Query
        → State Manager (build context)
        → Temporal RAG (retrieve active offers)
        → Planner Agent (LLM generates candidates)
        → Constraint Verifier (validate & rank)
        → Timeline Simulator (decision tree + future paths)
        → Reminder Agent (cancellation & deadline alerts)
        → Verified Recommendation (output)

This is the neuro-symbolic pipeline in action.
"""

from __future__ import annotations
import json
from datetime import date
from dataclasses import asdict

from models import UserProfile, WalletSnapshot
from state_manager import StateManagerAgent
from rag_pipeline import RAGPipeline, build_rag_pipeline
from planner_agent import PlannerAgent
from constraint_verifier import ConstraintVerifier, VerificationResult
from simulator import TimelineSimulator, print_decision_tree
from reminder_agent import ReminderAgent


class CreditCardOrchestrator:
    """
    Main orchestrator that runs the full agentic pipeline.

    Architecture:
    ┌─────────────┐
    │  User Query  │
    └──────┬──────┘
           ▼
    ┌─────────────────┐
    │ State Manager    │  → Builds WalletSnapshot
    │ (Agent 1)        │  → Prunes context for query type
    └──────┬──────────┘
           ▼
    ┌─────────────────┐
    │ Temporal RAG     │  → Filters expired offers (metadata)
    │ (Agent 2)        │  → Ranks by content similarity + recency
    └──────┬──────────┘
           ▼
    ┌─────────────────┐
    │ Planner Agent    │  → LLM generates candidate cards
    │ (Agent 3 — LLM)  │  → Outputs structured JSON
    └──────┬──────────┘
           ▼
    ┌─────────────────┐
    │ Constraint       │  → Validates against banking rules
    │ Verifier         │  → Calculates exact EV
    │ (Symbolic)       │  → Rejects invalid paths
    └──────┬──────────┘
           ▼
    ┌─────────────────┐
    │ Timeline         │  → Decision tree of future paths
    │ Simulator        │  → Optimal application sequence
    └──────┬──────────┘
           ▼
    ┌─────────────────┐
    │ Reminder         │  → Cancellation alerts
    │ Agent            │  → Bonus deadlines, fee reminders
    └──────┬──────────┘
           ▼
    ┌─────────────────┐
    │ Verified         │  → Top recommendation + reasoning
    │ Recommendation   │  → Decision tree + timeline
    └─────────────────┘
    """

    def __init__(
        self,
        user: UserProfile,
        api_key: str | None = None,
        model: str = "gpt-4o",
        rag_persist_dir: str | None = None,
    ):
        self.state_mgr = StateManagerAgent(user)
        if rag_persist_dir:
            self.rag = build_rag_pipeline(persist_dir=rag_persist_dir, verbose=True)
        else:
            self.rag = build_rag_pipeline(verbose=True)
        self.planner = PlannerAgent(api_key=api_key, model=model)
        self.user = user

    def run(
        self,
        query: str = "What is the best credit card to apply for right now?",
        ref_date: date | None = None,
        verbose: bool = True,
    ) -> dict:
        """
        Execute the full pipeline.

        Returns a dict with:
        - best_card: the highest-EV valid single card recommendation
        - all_results: all verification results
        - wallet_state: the current snapshot
        - rag_context: what the RAG retrieved
        - simulation: decision tree and optimal path
        - reminders: active cancellation/deadline reminders
        """
        d = ref_date or date.today()

        # ── Step 1: State Manager builds context ──────────────────
        if verbose:
            print("=" * 60)
            print("STEP 1: State Manager — Building wallet snapshot")
            print("=" * 60)

        snapshot = self.state_mgr.get_snapshot(d)
        wallet_context = self.state_mgr.get_context_for_query("next_card_recommendation")

        if verbose:
            print(f"  5/24 Status: {snapshot.chase_524_status}")
            print(f"  Active bonus chases: {len(snapshot.active_bonus_chases)}")
            print(f"  Monthly spend: ${self.user.total_monthly_spend:,.0f}")
            print(f"  Goal: {self.user.goal.value}")
            print()

        # ── Step 2: Temporal RAG retrieves active offers ──────────
        if verbose:
            print("=" * 60)
            print("STEP 2: Temporal RAG — Retrieving active offers")
            print("=" * 60)

        rag_context = self.rag.get_context_string(query, check_date=d, top_k=8)

        # Inject available card_ids so the LLM knows valid IDs
        from rag_card_source import load_card_database as load_rag_cards
        rag_cards = load_rag_cards()
        card_id_catalog = "\n\n## Valid card_id values (use ONLY these exact IDs):\n"
        for card in rag_cards:
            card_id_catalog += (
                f"- card_id=\"{card.card_id}\" → {card.name} "
                f"(issuer: {card.issuer.value}, bonus: {card.signup_bonus_points:,}, "
                f"fee: ${card.annual_fee:.0f}, "
                f"min_spend: ${card.min_spend:,.0f}/{card.min_spend_months}mo)\n"
            )
        # Inject trend summaries so the LLM knows if bonuses are at highs/lows
        trend_context = "\n\n## Bonus Trend Analysis (historical data):\n"
        try:
            from historical_trends import load_trends, find_card_trend
            trends = load_trends()
            if trends:
                for card in rag_cards[:30]:  # top 30 cards
                    trend = find_card_trend(card.name, trends)
                    if trend and len(trend.data_points) >= 2:
                        curr = trend.current_bonus
                        high = trend.all_time_high
                        avg = trend.average_bonus
                        n = len(trend.data_points)
                        if trend.is_at_high:
                            verdict = "★ AT ALL-TIME HIGH — recommend applying now"
                        elif curr and high and curr >= high * 0.9:
                            verdict = "Near all-time high — good time"
                        elif curr and avg and curr > avg:
                            verdict = "Above average"
                        else:
                            verdict = "Below average — consider waiting"
                        trend_context += (
                            f"- {card.name}: current={curr:,} | high={high:,} | "
                            f"avg={avg:,.0f} | {n} obs → {verdict}\n"
                        )
        except Exception:
            trend_context += "- (trend data unavailable)\n"

        rag_context_with_ids = rag_context + card_id_catalog + trend_context

        if verbose:
            # Show that expired offers are filtered
            all_chunks = len(self.rag.chunks)
            active_chunks = sum(1 for c in self.rag.chunks if c.is_active(d))
            expired_chunks = all_chunks - active_chunks
            print(f"  Total knowledge chunks: {all_chunks}")
            print(f"  Active (passed temporal filter): {active_chunks}")
            print(f"  Expired (FILTERED OUT): {expired_chunks}")
            print(f"  Card ID catalog: {len(rag_cards)} cards")
            print()

        # ── Step 3: Planner Agent generates candidates ────────────
        if verbose:
            print("=" * 60)
            print("STEP 3: Planner Agent — Generating single-card candidates")
            print("=" * 60)

        candidates = self.planner.generate_candidates(
            snapshot=snapshot,
            available_offers=rag_context_with_ids,
            user_query=query,
        )

        if verbose:
            print(f"  Generated {len(candidates)} card candidates")
            for i, seq in enumerate(candidates):
                print(f"  Candidate {i+1}: {seq[0].card_id}")
            print()

        # ── Step 4: Constraint Verifier validates & ranks ─────────
        if verbose:
            print("=" * 60)
            print("STEP 4: Constraint Verifier — Validating candidates")
            print("=" * 60)

        verifier = ConstraintVerifier(snapshot)
        results: list[tuple[int, VerificationResult]] = []

        for i, sequence in enumerate(candidates):
            card_id = sequence[0].card_id
            result = verifier.verify_single_card(card_id)
            results.append((i, result))

            if verbose:
                status = "VALID" if result.is_valid else "REJECTED"
                print(f"\n  Candidate {i+1} ({card_id}): {status}")
                print(f"  First-year EV: ${result.net_ev:,.0f}")
                if result.violations:
                    for v in result.violations:
                        print(f"    VIOLATION: {v.rule_name}: {v.message}")
                if result.warnings:
                    for w in result.warnings:
                        print(f"    WARNING: {w.rule_name}: {w.message}")

        # ── Step 5: Select best valid card ─────────────────────────
        valid_results = [(i, r) for i, r in results if r.is_valid]
        valid_results.sort(key=lambda x: x[1].net_ev, reverse=True)

        best = None
        best_card = None
        if valid_results:
            best_idx, best = valid_results[0]
            best_card = candidates[best_idx][0]

        if verbose:
            print()
            print("=" * 60)
            print("RESULT: Best Card to Apply for Right Now")
            print("=" * 60)
            if best and best_card:
                print(f"\n  Estimated first-year EV: ${best.net_ev:,.0f}")
                print(f"  Best card: {best_card.card_id}")
                if best_card.rationale:
                    print(f"     -> {best_card.rationale}")
                print(f"\n  Constraint check: {len(best.violations)} violations, "
                      f"{len(best.warnings)} warnings")
            else:
                print("\n  No valid cards found. All candidates violated hard rules.")
                print("  Check your 5/24 status or consider non-Chase options.")

        # ── Step 6: Timeline Simulator ─────────────────────────────
        if verbose:
            print()
            print("=" * 60)
            print("STEP 6: Timeline Simulator — Decision Tree")
            print("=" * 60)

        simulator = TimelineSimulator(self.user, ref_date=d)
        simulation = simulator.simulate(
            horizon_months=6,
            max_apps=3,
            top_k_per_step=3,
        )

        if verbose:
            print()
            print_decision_tree(simulation.decision_tree)
            print()
            print(simulation.summary)
            print()

        # ── Step 7: Reminder Agent ─────────────────────────────────
        if verbose:
            print("=" * 60)
            print("STEP 7: Reminder Agent — Cancellations & Deadlines")
            print("=" * 60)

        reminder_agent = ReminderAgent(self.user, ref_date=d)
        reminders = reminder_agent.generate_reminders()

        if verbose:
            if reminders:
                print(reminder_agent.get_reminders_summary())
            else:
                print("  No active reminders.\n")

        # ── Step 8: Trend Plots for Top Cards ─────────────────────
        trend_plot_path = None
        top_card_names = []
        for i, r in valid_results[:8]:
            card = candidates[i][0]
            # Map card_id back to card name
            from rag_card_source import get_card_by_id as rag_get
            card_obj = rag_get(card.card_id)
            if card_obj:
                top_card_names.append(card_obj.name)

        if top_card_names:
            try:
                from plot_trends import plot_recommended_cards
                import os
                plot_dir = os.path.dirname(os.path.abspath(__file__))
                trend_plot_path = os.path.join(plot_dir, "trend_plots.png")
                result_path = plot_recommended_cards(
                    top_card_names,
                    output_path=trend_plot_path,
                    title=f"Bonus Trends — Top {len(top_card_names)} Recommended Cards",
                )
                if verbose and result_path:
                    print("=" * 60)
                    print(f"STEP 8: Trend Plots → {result_path}")
                    print("=" * 60)
                    print()
            except Exception as e:
                if verbose:
                    print(f"  Trend plot skipped: {e}\n")

        return {
            "best_card": {
                "card_id": best_card.card_id,
                "rationale": best_card.rationale,
            } if best_card else None,
            "best_ev": best.net_ev if best else 0,
            "all_results": [
                {
                    "card_id": candidates[i][0].card_id,
                    "is_valid": r.is_valid,
                    "net_ev": r.net_ev,
                    "violations": len(r.violations),
                    "warnings": len(r.warnings),
                }
                for i, r in results
            ],
            "wallet_snapshot": json.loads(snapshot.to_prompt_json()),
            "rag_chunks_active": sum(1 for c in self.rag.chunks if c.is_active(d)),
            "rag_chunks_filtered": sum(1 for c in self.rag.chunks if not c.is_active(d)),
            "simulation": simulation.to_dict(),
            "reminders": [r.to_dict() for r in reminders],
            "trend_plot": trend_plot_path,
        }
