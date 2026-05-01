#!/usr/bin/env python3
"""
main.py — TimeAware CreditCardAgent Demo

Run the full agentic pipeline end-to-end, including the timeline simulator
and cancellation reminder agent.

Usage:
    # With OpenAI API key (uses real LLM):
    OPENAI_API_KEY=sk-... python main.py

    # Without API key (uses mock planner — still demos the full pipeline):
    python main.py

    # With a custom query:
    python main.py "I want to maximize travel points and I'm going to Europe in September"

    # Individual component demos:
    python main.py --verifier    # Just constraint engine
    python main.py --rag         # Full RAG pipeline demo (ingest + query + stats)
    python main.py --simulator   # Just timeline simulator
    python main.py --reminders   # Just cancellation/deadline reminders
    python main.py --crawler     # Demo data crawler (mock data)

    # RAG pipeline commands:
    python main.py --rag-ingest  # Ingest card DB + crawled data into persistent store
    python main.py --rag-query "best travel card"  # Query the RAG store
    python main.py --rag-refresh # Incremental crawl + upsert new data
    python main.py --rag-stats   # Show RAG store statistics
"""

import sys
import os
from datetime import date

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from state_manager import create_demo_profile
from orchestrator import CreditCardOrchestrator


def main():
    # ── Parse args ─────────────────────────────────────────────────
    query = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else (
        "What is the best credit card to apply for right now? "
    )

    api_key = os.environ.get("OPENAI_API_KEY", "")

    print()
    print("=" * 60)
    print("  TimeAware CreditCardAgent — Multi-Agent Pipeline")
    print("  CMU 11-766 LLM Applications")
    print("  Jiayi Huang & Yi Yang")
    print("=" * 60)
    print()

    if not api_key:
        print("NOTE: No OPENAI_API_KEY set — using mock Planner Agent.")
        print("   Set the env var to use real LLM reasoning.\n")
    else:
        model = os.environ.get("OPENAI_MODEL", "gpt-4o")
    print(f"Using OpenAI API (model: {model})\n")

    # ── Create demo user ───────────────────────────────────────────
    user = create_demo_profile()
    print(f"User: {user.name} ({user.user_type.value})")
    print(f"   Score: {user.credit_score} | History: {user.credit_history_years}yr")
    print(f"   Monthly spend: ${user.total_monthly_spend:,.0f}")
    print(f"   Goal: {user.goal.value}")
    print(f"   Current cards: {', '.join(c.card_name for c in user.held_cards)}")
    print(f"\nQuery: {query}\n")

    # ── Run the pipeline ───────────────────────────────────────────
    orchestrator = CreditCardOrchestrator(
        user=user,
        api_key=api_key if api_key else None,
        model=os.environ.get("OPENAI_MODEL", "gpt-4o"),
    )

    result = orchestrator.run(
        query=query,
        ref_date=date(2026, 3, 24),
        verbose=True,
    )

    # ── Summary ────────────────────────────────────────────────────
    print()
    print("-" * 60)
    print("PIPELINE SUMMARY")
    print("-" * 60)
    print(f"  RAG chunks active:    {result['rag_chunks_active']}")
    print(f"  RAG chunks filtered:  {result['rag_chunks_filtered']} (expired)")
    print(f"  Cards evaluated:      {len(result['all_results'])}")
    valid_count = sum(1 for r in result['all_results'] if r['is_valid'])
    print(f"  Valid cards:          {valid_count}")
    print(f"  Best EV:              ${result['best_ev']:,.0f}")
    if result['best_card']:
        print(f"  Recommended card:     {result['best_card']['card_id']}")
    sim = result.get('simulation', {})
    if sim.get('optimal_path'):
        print(f"  Optimal path length:  {len(sim['optimal_path'])} cards over "
              f"{sim['optimal_path'][-1].get('month', 0)} months")
    print(f"  Active reminders:     {len(result.get('reminders', []))}")
    print()


def demo_verifier_only():
    """Quick demo of just the constraint verifier (no LLM needed)."""
    from state_manager import create_demo_profile, StateManagerAgent
    from constraint_verifier import ConstraintVerifier, PlannedApplication

    print("\n-- Constraint Verifier Demo --\n")

    user = create_demo_profile()
    state = StateManagerAgent(user)
    snapshot = state.get_snapshot(date(2026, 3, 24))
    verifier = ConstraintVerifier(snapshot)

    # Test 1: Valid sequence
    print("Test 1: Chase -> Amex (should be VALID)")
    result = verifier.verify_sequence([
        PlannedApplication("chase_sapphire_preferred", 0, "Start with Chase under 5/24"),
        PlannedApplication("amex_gold", 4, "Then Amex Gold for dining"),
    ])
    print(f"  {result.summary()}\n")

    # Test 2: Both Sapphires (should FAIL)
    print("Test 2: CSP + CSR simultaneously (should FAIL — One Sapphire Rule)")
    result = verifier.verify_sequence([
        PlannedApplication("chase_sapphire_preferred", 0),
        PlannedApplication("chase_sapphire_reserve", 1),
    ])
    print(f"  {result.summary()}\n")

    # Test 3: Over 5/24 then Chase (should FAIL)
    print("Test 3: Push past 5/24 then apply Chase (should FAIL — 5/24)")
    result = verifier.verify_sequence([
        PlannedApplication("amex_gold", 0),
        PlannedApplication("citi_strata_premier", 1),
        PlannedApplication("capital_one_venture_x", 2),
        PlannedApplication("amex_blue_cash_preferred", 3),
        PlannedApplication("chase_sapphire_preferred", 4),
    ])
    print(f"  {result.summary()}\n")


def demo_temporal_rag():
    """Demo the full RAG pipeline: ingest → query → temporal filtering."""
    from rag_pipeline import RAGPipeline

    print("\n-- RAG Pipeline Demo --\n")

    # Build the pipeline with all sources (card DB + crawlers)
    pipeline = RAGPipeline()
    pipeline.ingest_all()

    ref_date = date.today()

    # Query 1: Chase Sapphire
    print(f"\nQuery: 'Chase Sapphire Preferred bonus' (date: {ref_date})\n")

    results = pipeline.query(
        "Chase Sapphire Preferred signup bonus",
        check_date=ref_date,
        top_k=5,
    )

    for chunk, score in results:
        active = "ACTIVE" if chunk.is_active(ref_date) else "EXPIRED"
        print(f"  [{active}] (score: {score:.3f}) [{chunk.source}]")
        print(f"    {chunk.content[:100]}...")
        print(f"    Valid: {chunk.valid_from} to {chunk.valid_to or 'ongoing'}")
        print()

    expired_found = any(not c.is_active(ref_date) for c, _ in results)
    if not expired_found:
        print("  Temporal filter working: expired offers correctly excluded!")
    else:
        print("  Bug: expired offer leaked through filter.")

    # Query 2: Dining/grocery cards
    print("\n\nQuery: 'best card for dining and groceries'\n")
    results = pipeline.query("best card for dining and groceries", check_date=ref_date, top_k=3)
    for i, (chunk, score) in enumerate(results, 1):
        print(f"  {i}. score={score:.3f} [{chunk.source}] {chunk.chunk_id}")
        print(f"     {chunk.content[:120]}...")

    # Show LLM context injection format
    print("\n\nFormatted context for LLM injection:")
    print("-" * 40)
    context = pipeline.get_context_string(
        "What is the best credit card to apply for right now?",
        check_date=ref_date,
        top_k=5,
    )
    print(context)

    # Stats
    pipeline.print_stats(check_date=ref_date)


def demo_simulator():
    """Demo the timeline simulator and decision tree."""
    from simulator import TimelineSimulator, print_decision_tree

    print("\n-- Timeline Simulator Demo --\n")

    user = create_demo_profile()
    simulator = TimelineSimulator(user, ref_date=date(2026, 3, 24))

    print("Simulating 12-month horizon with up to 3 card applications...\n")

    result = simulator.simulate(
        horizon_months=12,
        max_apps=3,
        top_k_per_step=3,
    )

    # Print timeline events
    print("UPCOMING EVENTS:")
    for event in result.timeline_events:
        urgency_marker = {"urgent": "!!!", "soon": ">>", "normal": "--"}.get(event.urgency, "--")
        print(f"  {urgency_marker} {event.date}: {event.description}")
    print()

    # Print decision tree
    print("DECISION TREE:")
    print_decision_tree(result.decision_tree)
    print()

    # Print optimal path
    print(result.summary)
    print()

    # Demo time-scroller: show state at different months
    print("TIME SCROLLER (wallet state at future months):")
    for month in [0, 3, 6, 9, 12]:
        state = simulator.get_snapshot_at_month(month)
        print(f"  Month {month} ({state['date']}): "
              f"5/24={state['chase_524_status']}, "
              f"cards={state['num_cards']}, "
              f"active_offers={state['active_offers']}")
    print()


def demo_reminders():
    """Demo the cancellation/reminder agent."""
    from reminder_agent import ReminderAgent
    from models import HeldCard, CardIssuer, GoalType, UserType, UserProfile

    print("\n-- Reminder Agent Demo --\n")

    # Create a user with cards that trigger various reminders
    user = UserProfile(
        name="Demo User",
        user_type=UserType.WORKING,
        credit_score=760,
        credit_history_years=5,
        monthly_spend={
            "dining": 400, "grocery": 300, "travel": 200,
            "gas": 100, "other": 500,
        },
        goal=GoalType.TRAVEL,
        held_cards=[
            # Card with upcoming annual fee
            HeldCard(
                card_id="chase_sapphire_preferred",
                card_name="Chase Sapphire Preferred",
                issuer=CardIssuer.CHASE,
                opened_date=date(2025, 4, 15),
                annual_fee=95,
                bonus_earned=True,
                is_active=True,
                annual_fee_next_due=date(2026, 4, 15),
            ),
            # Card with active bonus chase
            HeldCard(
                card_id="amex_gold",
                card_name="Amex Gold",
                issuer=CardIssuer.AMEX,
                opened_date=date(2026, 1, 10),
                annual_fee=250,
                bonus_earned=False,
                bonus_deadline=date(2026, 4, 10),
                spend_toward_bonus=2500,
                min_spend_required=6000,
                is_active=True,
            ),
            # No-AF keeper card
            HeldCard(
                card_id="chase_freedom_unlimited",
                card_name="Chase Freedom Unlimited",
                issuer=CardIssuer.CHASE,
                opened_date=date(2023, 8, 1),
                annual_fee=0,
                bonus_earned=True,
                is_active=True,
            ),
        ],
    )

    agent = ReminderAgent(user, ref_date=date(2026, 3, 24))
    print(agent.get_reminders_summary())


def demo_crawler():
    """Demo the data crawler (uses mock data)."""
    from data_crawler import crawl_all_sources

    print("\n-- Data Crawler Demo --\n")
    print("(Using mock data — set REDDIT_CLIENT_ID/SERPAPI_KEY for real crawling)\n")

    chunks = crawl_all_sources()
    for chunk in chunks:
        print(f"  [{chunk.source}] {chunk.chunk_id}")
        print(f"    {chunk.content[:100]}...")
        print(f"    Cards: {chunk.card_ids} | Tags: {chunk.tags}")
        print(f"    Valid: {chunk.valid_from} to {chunk.valid_to or 'ongoing'}")
        print()


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""

    if arg == "--verifier":
        demo_verifier_only()
    elif arg == "--rag":
        demo_temporal_rag()
    elif arg == "--simulator":
        demo_simulator()
    elif arg == "--reminders":
        demo_reminders()
    elif arg == "--crawler":
        demo_crawler()
    elif arg == "--rag-ingest":
        from rag_pipeline import RAGPipeline
        pipeline = RAGPipeline()
        crawl = "--no-crawl" not in sys.argv
        pipeline.ingest_all()
    elif arg == "--rag-query":
        from rag_pipeline import build_rag_pipeline
        query_text = sys.argv[2] if len(sys.argv) > 2 else "best credit card"
        pipeline = build_rag_pipeline(verbose=False)
        print(f"\nQuery: {query_text}\n{'=' * 60}")
        results = pipeline.query(query_text, top_k=8)
        for i, (chunk, score) in enumerate(results, 1):
            print(f"\n  {i}. score={score:.3f} [{chunk.source}] {chunk.chunk_id}")
            print(f"     {chunk.content[:150]}...")
        print()
    elif arg == "--rag-refresh":
        from rag_pipeline import build_rag_pipeline
        pipeline = build_rag_pipeline(verbose=False)
        pipeline.refresh()
    elif arg == "--rag-stats":
        from rag_pipeline import build_rag_pipeline
        pipeline = build_rag_pipeline(verbose=False)
        pipeline.print_stats()
    elif arg == "":
        # No args: run individual demos first, then full pipeline
        demo_verifier_only()
        demo_temporal_rag()
        demo_simulator()
        demo_reminders()
        main()
    else:
        # Treat as a custom query for the full pipeline
        main()
