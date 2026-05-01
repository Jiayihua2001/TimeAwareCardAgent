#!/usr/bin/env python3
"""
validate_against_doc.py — Validate agent recommendations against Doctor of Credit

Scrapes the live DoC "Best Current Credit Card Sign Up Bonuses" page, compares
it against the agent's top recommendations for a given user profile, and reports:

  1. Coverage: how many of the agent's picks appear on DoC's list?
  2. Ranking alignment: where do the agent's picks rank on DoC?
  3. Missed opportunities: high-ranked DoC cards the agent didn't recommend
  4. Structured data quality: parsed fields vs. raw data sanity check

Usage:
    python validate_against_doc.py                # Default demo profile
    python validate_against_doc.py --parse-only   # Just show parsed DoC data
"""

import sys
import os
from datetime import date
from dataclasses import asdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from data_crawler import DocCrawler, DocCardOffer, _extract_card_ids
from state_manager import create_demo_profile, StateManagerAgent
from constraint_verifier import ConstraintVerifier
from card_database import load_card_database, get_card_by_id


# ── DoC Scraper ───────────────────────────────────────────────────────

def scrape_doc_offers() -> list[DocCardOffer]:
    """Scrape Doctor of Credit and return structured offers."""
    crawler = DocCrawler()
    crawler._scrape_best_offers_page()  # populates .structured_offers
    return crawler.structured_offers


# ── Validation ────────────────────────────────────────────────────────

def validate(verbose: bool = True):
    """
    Run the full validation pipeline:
      1. Scrape DoC for current offers
      2. Run the agent pipeline (constraint verifier) for a demo user
      3. Compare and report
    """
    ref_date = date.today()

    # ── Step 1: Scrape DoC ────────────────────────────────────────
    if verbose:
        print("=" * 70)
        print("  VALIDATION: Agent Recommendations vs Doctor of Credit")
        print(f"  Date: {ref_date}")
        print("=" * 70)
        print("\n[1] Scraping Doctor of Credit best-offers page...")

    doc_offers = scrape_doc_offers()
    personal_offers = [o for o in doc_offers if o.section == "personal"]
    business_offers = [o for o in doc_offers if o.section == "business"]

    if verbose:
        print(f"    Found {len(doc_offers)} total offers "
              f"({len(personal_offers)} personal, {len(business_offers)} business)")

    # ── Step 2: Run agent constraint verifier ─────────────────────
    if verbose:
        print("\n[2] Running agent constraint verifier for demo user...")

    user = create_demo_profile()
    state = StateManagerAgent(user)
    snapshot = state.get_snapshot(ref_date)
    verifier = ConstraintVerifier(snapshot)

    # Verify all cards in our database
    cards = load_card_database()
    agent_results = []
    for card in cards:
        result = verifier.verify_single_card(card.card_id)
        agent_results.append((card, result))

    # Sort by EV descending
    agent_results.sort(key=lambda x: x[1].net_ev, reverse=True)
    valid_results = [(c, r) for c, r in agent_results if r.is_valid]

    if verbose:
        print(f"    User: {user.name} | Score: {user.credit_score} | "
              f"5/24: {snapshot.chase_524_status} | Goal: {user.goal.value}")
        print(f"    Cards evaluated: {len(cards)} | Valid: {len(valid_results)}")
        print(f"\n    Agent's top 10 recommendations (by EV):")
        for i, (card, result) in enumerate(valid_results[:10], 1):
            warns = f" ⚠ {len(result.warnings)} warnings" if result.warnings else ""
            print(f"      {i:2d}. {card.name:<40s} EV: ${result.net_ev:>7,.0f}{warns}")

    # ── Step 3: Cross-reference ───────────────────────────────────
    if verbose:
        print("\n[3] Cross-referencing agent picks against DoC rankings...")
        print()

    # Build lookup: card_id → DoC offer(s)
    doc_by_card_id: dict[str, list[DocCardOffer]] = {}
    for offer in doc_offers:
        # Use the same card_id extraction as our crawler
        ids = _extract_card_ids(offer.heading + " " + offer.card_name)
        for cid in ids:
            if cid not in doc_by_card_id:
                doc_by_card_id[cid] = []
            doc_by_card_id[cid].append(offer)

    # Check each agent recommendation against DoC
    if verbose:
        print("  AGENT PICK                                 EV       DoC MATCH")
        print("  " + "-" * 66)

    found_on_doc = 0
    not_on_doc = 0
    rank_sum = 0

    for i, (card, result) in enumerate(valid_results[:10], 1):
        doc_matches = doc_by_card_id.get(card.card_id, [])
        if doc_matches:
            found_on_doc += 1
            best_match = min(doc_matches, key=lambda o: o.rank)
            rank_sum += best_match.rank
            section = best_match.section[:4]
            if verbose:
                print(f"  {i:2d}. {card.name:<40s} ${result.net_ev:>6,.0f}   "
                      f"✓ DoC #{best_match.rank} ({section})")
        else:
            not_on_doc += 1
            if verbose:
                print(f"  {i:2d}. {card.name:<40s} ${result.net_ev:>6,.0f}   "
                      f"✗ Not on DoC list")

    if verbose:
        print()
        print(f"  Coverage:   {found_on_doc}/10 agent picks found on DoC")
        if found_on_doc > 0:
            print(f"  Avg DoC rank: #{rank_sum / found_on_doc:.1f} "
                  f"(lower = better aligned with DoC)")

    # ── Step 4: Missed opportunities ──────────────────────────────
    if verbose:
        print("\n[4] Potential missed opportunities (top DoC cards not in agent's top 10)...")
        print()

    agent_top_ids = {c.card_id for c, _ in valid_results[:10]}

    missed = []
    for offer in personal_offers[:20]:  # top 20 DoC personal cards
        offer_card_ids = _extract_card_ids(offer.heading + " " + offer.card_name)
        if not any(cid in agent_top_ids for cid in offer_card_ids):
            missed.append(offer)

    if verbose:
        if missed:
            for offer in missed[:10]:
                bonus = f"{offer.bonus_points:,} {offer.bonus_currency}" if offer.bonus_points else "N/A"
                fee = f"${offer.annual_fee:.0f}" if offer.annual_fee is not None else "?"
                print(f"    DoC #{offer.rank:2d}: {offer.card_name:<40s} "
                      f"Bonus: {bonus:<20s} Fee: {fee}")
            print(f"\n    → {len(missed)} DoC top-20 personal cards not in agent's top 10.")
            print("    (May be missing from card_database.json, or filtered by constraints)")
        else:
            print("    None — agent covers all top DoC personal cards!")

    # ── Step 5: Structured data quality check ─────────────────────
    if verbose:
        print("\n[5] Structured data quality (parsed from DoC page)...")
        print()

        total = len(doc_offers)
        has_bonus = sum(1 for o in doc_offers if o.bonus_points)
        has_fee = sum(1 for o in doc_offers if o.annual_fee is not None)
        has_spend = sum(1 for o in doc_offers if o.min_spend)
        has_expiry = sum(1 for o in doc_offers if o.expiry_date)
        has_review = sum(1 for o in doc_offers if o.review_url)
        has_highest = sum(1 for o in doc_offers if o.is_highest_ever)

        print(f"    Total offers on DoC:  {total}")
        print(f"    Bonus parsed:         {has_bonus}/{total} ({100*has_bonus//total}%)")
        print(f"    Annual fee parsed:    {has_fee}/{total} ({100*has_fee//total}%)")
        print(f"    Min spend parsed:     {has_spend}/{total} ({100*has_spend//total}%)")
        print(f"    Expiry date found:    {has_expiry}/{total}")
        print(f"    Review link found:    {has_review}/{total} ({100*has_review//total}%)")
        print(f"    'Highest ever' flag:  {has_highest}/{total}")

        # Cross-validate bonus amounts with our card database
        print(f"\n    Cross-validation: DoC bonus vs card_database.json")
        print(f"    {'Card':<40s} {'DoC Bonus':<18s} {'DB Bonus':<18s} {'Match?'}")
        print(f"    {'-'*90}")

        for offer in personal_offers[:15]:
            offer_card_ids = _extract_card_ids(offer.heading + " " + offer.card_name)
            for cid in offer_card_ids:
                db_card = get_card_by_id(cid)
                if db_card and offer.bonus_points:
                    doc_bonus = f"{offer.bonus_points:,} {offer.bonus_currency}"
                    db_bonus = f"{db_card.signup_bonus_points:,} pts"

                    # Check if DoC bonus differs from our DB
                    doc_pts = offer.bonus_points
                    db_pts = db_card.signup_bonus_points
                    if offer.bonus_currency in ("$", "nights"):
                        match = "~"  # different units, can't directly compare
                    elif abs(doc_pts - db_pts) < 100:
                        match = "✓"
                    elif doc_pts > db_pts:
                        match = f"⚠ DoC higher (+{doc_pts - db_pts:,})"
                    else:
                        match = f"⚠ DB higher (+{db_pts - doc_pts:,})"

                    print(f"    {db_card.name:<40s} {doc_bonus:<18s} {db_bonus:<18s} {match}")

    print()
    return {
        "doc_total": len(doc_offers),
        "agent_top10_on_doc": found_on_doc,
        "avg_doc_rank": rank_sum / found_on_doc if found_on_doc > 0 else None,
        "missed_top20": len(missed),
        "parse_coverage": {
            "bonus": has_bonus,
            "fee": has_fee,
            "spend": has_spend,
            "total": total,
        },
    }


# ── Parse-only mode ──────────────────────────────────────────────────

def show_parsed_offers():
    """Just show all parsed DoC offers (no agent comparison)."""
    print("=" * 70)
    print("  Doctor of Credit — Parsed Structured Offers")
    print(f"  Scraped: {date.today()}")
    print("=" * 70)

    offers = scrape_doc_offers()

    current_section = ""
    for offer in offers:
        if offer.section != current_section:
            current_section = offer.section
            label = {"personal": "PERSONAL CARDS",
                     "business": "BUSINESS CARDS",
                     "targeted": "TARGETED/YMMV"}.get(current_section, current_section.upper())
            print(f"\n  === {label} ===\n")

        bonus = f"{offer.bonus_points:,} {offer.bonus_currency}" if offer.bonus_points else "N/A"
        fee_str = f"${offer.annual_fee:.0f}" if offer.annual_fee is not None else "?"
        if offer.annual_fee_waived_y1:
            fee_str += " (waived Y1)"
        spend_str = f"${offer.min_spend:,.0f}" if offer.min_spend else "?"
        if offer.min_spend_months:
            spend_str += f"/{offer.min_spend_months}mo"
        expiry = offer.expiry_date.isoformat() if offer.expiry_date else "-"
        highest = " ★" if offer.is_highest_ever else ""

        print(f"  #{offer.rank:2d} {offer.card_name:<42s} "
              f"Bonus: {bonus:<20s} Fee: {fee_str:<16s} "
              f"Spend: {spend_str:<14s} Exp: {expiry}{highest}")

    print(f"\n  Total: {len(offers)} offers")
    print()


# ── CLI ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if "--parse-only" in sys.argv:
        show_parsed_offers()
    else:
        validate()
