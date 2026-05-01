"""
cli.py — Unified command-line interface for card-agent

After `pip install -e .`, the `card-agent` command becomes available:

    card-agent ingest              # Full ingest (DoC + USCCG live crawl)
    card-agent query "<query>"     # Query the RAG store
    card-agent refresh             # Incremental crawl + upsert
    card-agent stats               # Show RAG store statistics
    card-agent trends build        # Build historical bonus trends
    card-agent trends show <card>  # Show trend for a specific card
    card-agent trends summary      # Show all card trend summaries
    card-agent plot <card1> ...    # Plot trends for given cards
    card-agent run                 # Run full recommendation pipeline
    card-agent validate            # Validate agent picks vs DoC
    card-agent test-users          # Run pipeline on all test user profiles
    card-agent --help              # Show this help
"""

from __future__ import annotations
import argparse
import os
import sys
from datetime import date


def _cmd_ingest(args):
    """Full ingest: crawl live sources + embed + store."""
    from rag_pipeline import RAGPipeline
    pipeline = RAGPipeline()
    pipeline.ingest_all()


def _cmd_query(args):
    """Query the RAG store."""
    from rag_pipeline import build_rag_pipeline
    pipeline = build_rag_pipeline(verbose=False)

    check_date = date.fromisoformat(args.date) if args.date else None
    print(f"\nQuery: {args.query}")
    if check_date:
        print(f"Date: {check_date}")
    print("=" * 60)

    results = pipeline.query(args.query, check_date=check_date, top_k=args.top_k)
    for i, (chunk, score) in enumerate(results, 1):
        active = "ACTIVE" if chunk.is_active(check_date or date.today()) else "EXPIRED"
        print(f"\n  {i}. [{active}] score={score:.3f} [{chunk.source}] {chunk.chunk_id}")
        print(f"     {chunk.content[:200]}...")


def _cmd_refresh(args):
    """Incremental refresh of the RAG store."""
    from rag_pipeline import build_rag_pipeline
    pipeline = build_rag_pipeline(verbose=False)
    pipeline.refresh()


def _cmd_stats(args):
    """Show RAG store statistics."""
    from rag_pipeline import build_rag_pipeline
    pipeline = build_rag_pipeline(verbose=False)
    pipeline.print_stats()


def _cmd_trends(args):
    """Manage historical bonus trends."""
    if args.subcmd == "build":
        from historical_trends import build_trends
        build_trends(quick=args.quick)
    elif args.subcmd == "show":
        from historical_trends import load_trends, find_card_trend, get_trend_context
        trends = load_trends()
        if not trends:
            print("No trend data. Run: card-agent trends build")
            return
        query = " ".join(args.card)
        trend = find_card_trend(query, trends)
        if not trend:
            print(f"No trend found for '{query}'")
            return
        print(f"\n  {trend.card_name}")
        print(f"  {trend.summary()}")
        print(f"\n  {'Date':<10s} {'Bonus':<15s} {'Fee':<10s} {'Spend':<15s}")
        print(f"  {'-'*50}")
        for dp in trend.data_points:
            bonus = f"{dp.bonus_points:,} {dp.bonus_currency}"
            fee = f"${dp.annual_fee:.0f}" if dp.annual_fee is not None else "?"
            spend = f"${dp.min_spend:,.0f}" if dp.min_spend else "?"
            print(f"  {dp.date:<10s} {bonus:<15s} {fee:<10s} {spend:<15s}")
        print(f"\n  {get_trend_context(query, trends)}")
    elif args.subcmd == "summary":
        from historical_trends import load_trends
        trends = load_trends()
        if not trends:
            print("No trend data. Run: card-agent trends build")
            return
        sorted_trends = sorted(trends.values(), key=lambda t: len(t.data_points), reverse=True)
        print(f"\n  {'Card':<45s} {'Current':<10s} {'High':<10s} {'Avg':<10s} {'Obs':<5s} Status")
        print(f"  {'-'*95}")
        for trend in sorted_trends:
            if len(trend.data_points) < 2:
                continue
            curr = f"{trend.current_bonus:,}" if trend.current_bonus else "?"
            high = f"{trend.all_time_high:,}" if trend.all_time_high else "?"
            avg = f"{trend.average_bonus:,.0f}" if trend.average_bonus else "?"
            status = "★ HIGH" if trend.is_at_high else ""
            print(f"  {trend.card_name:<45s} {curr:<10s} {high:<10s} {avg:<10s} "
                  f"{len(trend.data_points):<5d} {status}")


def _cmd_plot(args):
    """Plot trends for given cards."""
    from plot_trends import plot_recommended_cards
    path = plot_recommended_cards(args.cards, output_path=args.output)
    if path:
        print(f"Plot saved: {path}")


def _cmd_run(args):
    """Run the full recommendation pipeline."""
    from state_manager import create_demo_profile
    from orchestrator import CreditCardOrchestrator

    user = create_demo_profile()
    api_key = os.environ.get("OPENAI_API_KEY", "")

    orch = CreditCardOrchestrator(
        user=user,
        api_key=api_key if api_key else None,
        model=args.model,
    )

    query = args.query or "What is the best credit card to apply for right now?"
    result = orch.run(
        query=query,
        ref_date=date.today(),
        verbose=True,
    )

    print()
    print("=" * 60)
    print("FINAL RESULT")
    print("=" * 60)
    if result["best_card"]:
        print(f"  Card:  {result['best_card']['card_id']}")
        print(f"  EV:    ${result['best_ev']:,.0f}")
    if result.get("trend_plot"):
        print(f"  Trend plot: {result['trend_plot']}")


def _cmd_validate(args):
    """Validate agent recommendations against Doctor of Credit."""
    from validate_against_doc import validate
    validate()


def _cmd_test_users(args):
    """Run the pipeline on all test user profiles in test_users.json."""
    import json
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_users.json")
    if not os.path.exists(path):
        print(f"Missing {path}")
        return
    with open(path) as f:
        data = json.load(f)
    for user in data.get("users", []):
        print(f"\n── {user['name']} ({user['persona']})")
        print(f"   Query: {user['query']}")
        print(f"   Our rec: {user.get('our_recommendation', {}).get('card', 'N/A')}")


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse CLI parser."""
    parser = argparse.ArgumentParser(
        prog="card-agent",
        description="Time-aware neuro-symbolic credit card recommendation agent.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Run `card-agent <command> --help` for command-specific help.",
    )
    parser.add_argument("--version", action="version", version="card-agent 0.1.0")

    subparsers = parser.add_subparsers(dest="cmd", metavar="COMMAND")

    # ingest
    p_ingest = subparsers.add_parser("ingest", help="Full ingest (DoC + USCCG live crawl)")
    p_ingest.set_defaults(func=_cmd_ingest)

    # query
    p_query = subparsers.add_parser("query", help="Query the RAG store")
    p_query.add_argument("query", type=str, help="Search query")
    p_query.add_argument("--date", type=str, help="Check date YYYY-MM-DD")
    p_query.add_argument("--top-k", type=int, default=8, help="Top K results (default 8)")
    p_query.set_defaults(func=_cmd_query)

    # refresh
    p_refresh = subparsers.add_parser("refresh", help="Incremental crawl + upsert")
    p_refresh.set_defaults(func=_cmd_refresh)

    # stats
    p_stats = subparsers.add_parser("stats", help="Show RAG store statistics")
    p_stats.set_defaults(func=_cmd_stats)

    # trends
    p_trends = subparsers.add_parser("trends", help="Historical bonus trend management")
    trend_sub = p_trends.add_subparsers(dest="subcmd", required=True)
    p_trends_build = trend_sub.add_parser("build", help="Build trends from Wayback Machine")
    p_trends_build.add_argument("--quick", action="store_true", help="Last 12 months only")
    p_trends_show = trend_sub.add_parser("show", help="Show trend for a specific card")
    p_trends_show.add_argument("card", nargs="+", help="Card name or ID")
    p_trends_summary = trend_sub.add_parser("summary", help="All cards summary")
    p_trends.set_defaults(func=_cmd_trends)

    # plot
    p_plot = subparsers.add_parser("plot", help="Plot bonus trends for cards")
    p_plot.add_argument("cards", nargs="+", help="Card names to plot")
    p_plot.add_argument("--output", default="trend_plots.png", help="Output PNG path")
    p_plot.set_defaults(func=_cmd_plot)

    # run
    p_run = subparsers.add_parser("run", help="Run full recommendation pipeline")
    p_run.add_argument("--query", type=str, help="User query")
    p_run.add_argument("--model", default=os.environ.get("OPENAI_MODEL", "gpt-4o"),
                       help="LLM model (default: gpt-4o; set OPENAI_MODEL to override)")
    p_run.set_defaults(func=_cmd_run)

    # validate
    p_validate = subparsers.add_parser("validate", help="Validate against Doctor of Credit")
    p_validate.set_defaults(func=_cmd_validate)

    # test-users
    p_test = subparsers.add_parser("test-users", help="List test user profiles")
    p_test.set_defaults(func=_cmd_test_users)

    return parser


def main():
    """Main CLI entry point."""
    parser = build_parser()
    args = parser.parse_args()

    if not args.cmd:
        parser.print_help()
        sys.exit(0)

    args.func(args)


if __name__ == "__main__":
    main()
