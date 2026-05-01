#!/usr/bin/env python3
"""
daily_refresh.py — Daily RAG + trend refresh

Re-scrapes Doctor of Credit, rebuilds the RAG card cache, and appends
today's snapshot to the bonus-trend database. Idempotent (safe to run
multiple times).

Usage:
    # Run locally
    python daily_refresh.py

    # Cron (3am daily):
    0 3 * * * cd /path/to/card_agent && python3 daily_refresh.py >> refresh.log 2>&1

Writes a status file `last_refresh.json` with the timestamp + result
counts. The `/status` endpoint reads this.
"""

from __future__ import annotations
import json
import os
import sys
from datetime import datetime, timezone

# Ensure card_agent modules are importable regardless of cwd
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

STATUS_FILE = os.path.join(_HERE, "last_refresh.json")


def write_status(payload: dict):
    """Persist refresh status to disk for /status endpoint to read."""
    try:
        with open(STATUS_FILE, "w") as f:
            json.dump(payload, f, indent=2)
    except Exception as e:
        print(f"[warn] could not write status file: {e}")


def read_status() -> dict | None:
    """Read last-refresh status."""
    if not os.path.exists(STATUS_FILE):
        return None
    try:
        with open(STATUS_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return None


def run_refresh(verbose: bool = True) -> dict:
    """
    Do the full daily refresh:
      1. Invalidate in-memory card cache and re-scrape DoC
      2. Persist fresh scrape to disk cache (rag_card_cache.json)
      3. Append today's snapshot to bonus_trends.json
    """
    t0 = datetime.now(timezone.utc)
    if verbose:
        print(f"[{t0.isoformat()}] Starting daily refresh...")

    status = {
        "started_at": t0.isoformat(),
        "finished_at": None,
        "duration_sec": None,
        "cards_scraped": 0,
        "trends_tracked": 0,
        "new_trend_points": 0,
        "success": False,
        "error": None,
    }

    try:
        # ── 1. Refresh card cache ──────────────────────────────────
        from rag_card_source import clear_cache, load_card_database

        clear_cache()
        cards = load_card_database()  # triggers scrape + save_cache
        status["cards_scraped"] = len(cards)
        if verbose:
            print(f"  → {len(cards)} cards scraped + cached to disk")

        # ── 2. Append today's snapshot to trends ───────────────────
        from data_crawler import DocCrawler
        from historical_trends import load_trends, save_trends, BonusDataPoint, CardTrend
        from data_crawler import _extract_card_ids
        import re as _re

        crawler = DocCrawler()
        crawler._scrape_best_offers_page()
        offers = crawler.structured_offers

        trends = load_trends()
        today = datetime.now().strftime("%Y-%m")
        new_points = 0
        for offer in offers:
            if not offer.bonus_points:
                continue
            key = _re.sub(r"\s+", " ", offer.card_name.lower().strip())
            if key not in trends:
                trends[key] = CardTrend(
                    card_name=offer.card_name,
                    card_ids=_extract_card_ids(offer.heading + " " + offer.card_name),
                    data_points=[],
                )
            existing_dates = {dp.date for dp in trends[key].data_points}
            if today not in existing_dates:
                trends[key].data_points.append(BonusDataPoint(
                    date=today,
                    bonus_points=offer.bonus_points,
                    bonus_currency=offer.bonus_currency,
                    annual_fee=offer.annual_fee,
                    min_spend=offer.min_spend,
                    min_spend_months=offer.min_spend_months,
                    card_name=offer.card_name,
                    section=offer.section,
                    rank=offer.rank,
                ))
                new_points += 1

        save_trends(trends)
        status["trends_tracked"] = len(trends)
        status["new_trend_points"] = new_points
        if verbose:
            print(f"  → {new_points} new trend data points for {today} ({len(trends)} cards tracked total)")

        status["success"] = True

    except Exception as e:
        status["error"] = f"{type(e).__name__}: {e}"
        if verbose:
            print(f"  [error] {status['error']}")
            import traceback
            traceback.print_exc()

    t1 = datetime.now(timezone.utc)
    status["finished_at"] = t1.isoformat()
    status["duration_sec"] = (t1 - t0).total_seconds()

    write_status(status)
    if verbose:
        ok = "ok" if status["success"] else "FAILED"
        print(f"[{t1.isoformat()}] Done ({status['duration_sec']:.1f}s) — {ok}")

    return status


if __name__ == "__main__":
    result = run_refresh(verbose=True)
    sys.exit(0 if result["success"] else 1)
