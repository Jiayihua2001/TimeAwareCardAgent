#!/usr/bin/env python3
"""
historical_trends.py — Build historical signup bonus trends from Wayback Machine

Scrapes archived DoC "Best Current Credit Card Sign Up Bonuses" pages from
the Wayback Machine (2017–present, ~80 monthly snapshots) and extracts
structured bonus data for each card at each point in time.

This produces a JSON database of historical bonus trends that can answer:
  - "Is this bonus at its all-time high?"
  - "What's the average bonus for this card?"
  - "When was the last time the bonus was higher?"

Usage:
    python historical_trends.py build          # Scrape all snapshots (slow, ~10 min)
    python historical_trends.py build --quick  # Just last 12 months
    python historical_trends.py show CSR       # Show trend for a card
    python historical_trends.py summary        # Show all cards' trend summaries
"""

from __future__ import annotations
import json
import os
import re
import sys
from datetime import date, datetime
from dataclasses import dataclass, field, asdict
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import requests
from bs4 import BeautifulSoup

from data_crawler import _parse_bonus_from_heading, _parse_annual_fee, _parse_min_spend, _extract_card_ids

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

TRENDS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bonus_trends.json")


# ── Data Structures ──────────────────────────────────────────────────

@dataclass
class BonusDataPoint:
    """A single bonus observation at a point in time."""
    date: str              # "2024-02"
    bonus_points: int
    bonus_currency: str    # "points", "miles", "$"
    annual_fee: Optional[float]
    min_spend: Optional[float]
    min_spend_months: Optional[int]
    card_name: str
    section: str           # "personal" or "business"
    rank: int              # position on DoC list


@dataclass
class CardTrend:
    """Historical trend for a single card."""
    card_name: str
    card_ids: list[str]    # mapped card IDs
    data_points: list[BonusDataPoint]

    @property
    def current_bonus(self) -> Optional[int]:
        if self.data_points:
            return self.data_points[-1].bonus_points
        return None

    @property
    def all_time_high(self) -> Optional[int]:
        if self.data_points:
            return max(dp.bonus_points for dp in self.data_points)
        return None

    @property
    def all_time_low(self) -> Optional[int]:
        if self.data_points:
            return min(dp.bonus_points for dp in self.data_points)
        return None

    @property
    def average_bonus(self) -> Optional[float]:
        if self.data_points:
            return sum(dp.bonus_points for dp in self.data_points) / len(self.data_points)
        return None

    @property
    def is_at_high(self) -> bool:
        return self.current_bonus is not None and self.current_bonus >= (self.all_time_high or 0)

    def summary(self) -> str:
        if not self.data_points:
            return f"{self.card_name}: no data"
        curr = self.current_bonus
        high = self.all_time_high
        avg = self.average_bonus
        low = self.all_time_low
        at_high = " ★ AT ALL-TIME HIGH" if self.is_at_high else ""
        return (
            f"{self.card_name}: current={curr:,} | "
            f"high={high:,} | avg={avg:,.0f} | low={low:,} | "
            f"{len(self.data_points)} observations{at_high}"
        )


# ── Wayback Machine Scraper ─────────────────────────────────────────

def get_wayback_snapshots(url: str = "doctorofcredit.com/best-current-credit-card-sign-bonuses/") -> list[str]:
    """Get all monthly Wayback Machine snapshot timestamps for the DoC page."""
    cdx_url = (
        f"https://web.archive.org/cdx/search/cdx?"
        f"url={url}&output=json&fl=timestamp,statuscode"
        f"&filter=statuscode:200&collapse=timestamp:6"
    )
    resp = requests.get(cdx_url, headers=HEADERS, timeout=60)
    data = resp.json()
    # Skip header row
    return [row[0] for row in data[1:]]


def parse_wayback_snapshot(timestamp: str) -> list[dict]:
    """Fetch and parse one Wayback Machine snapshot of the DoC best-offers page."""
    import time
    url = (
        f"https://web.archive.org/web/{timestamp}/"
        f"https://www.doctorofcredit.com/best-current-credit-card-sign-bonuses/"
    )

    # Retry with backoff
    resp = None
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=90, allow_redirects=True)
            if resp.status_code == 200:
                break
            if resp.status_code == 429:  # rate limited
                time.sleep(10 * (attempt + 1))
                continue
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
            if attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            return []
        except requests.exceptions.RequestException:
            return []

    if resp is None or resp.status_code != 200:
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    article = soup.select_one(".entry-content")
    if not article:
        return []

    year_month = f"{timestamp[:4]}-{timestamp[4:6]}"
    results = []
    current_section = ""
    rank_personal = 0
    rank_business = 0

    for heading in article.select("h2, h3"):
        heading_text = heading.get_text(strip=True)

        if heading.name == "h2":
            h2_lower = heading_text.lower()
            if "personal" in h2_lower:
                current_section = "personal"
            elif "business" in h2_lower:
                current_section = "business"
            elif "targeted" in h2_lower or "ymmv" in h2_lower:
                current_section = "targeted"
            elif "not on list" in h2_lower:
                current_section = "not_on_list"
            continue

        if heading.name != "h3":
            continue
        if current_section in ("not_on_list", "targeted"):
            continue

        if current_section == "personal":
            rank_personal += 1
            rank = rank_personal
        elif current_section == "business":
            rank_business += 1
            rank = rank_business
        else:
            rank = 0

        # Get body text
        body_parts = []
        sibling = heading.find_next_sibling()
        while sibling and sibling.name not in ("h3", "h2"):
            text = sibling.get_text(strip=True)
            if text:
                body_parts.append(text)
            sibling = sibling.find_next_sibling()
        body_text = " ".join(body_parts)

        # Parse structured fields
        bonus_points, bonus_currency = _parse_bonus_from_heading(heading_text)
        if bonus_points is None:
            continue

        full_text = f"{heading_text}. {body_text}"
        annual_fee, _ = _parse_annual_fee(full_text)
        min_spend, min_spend_months = _parse_min_spend(body_text)

        # Card name
        card_name = re.split(r'[:\–—]', heading_text)[0].strip()
        card_name = re.sub(r'\s*\d[\d,]*\s*(points?|miles?|pts?|nights?).*$', '', card_name, flags=re.IGNORECASE).strip()
        card_name = re.sub(r'\s+\d[\d,]*\s*(\+.*)?$', '', card_name).strip()
        card_name = re.sub(r'\s*\$\d+.*$', '', card_name).strip()
        if not card_name:
            card_name = heading_text[:50]

        card_ids = _extract_card_ids(heading_text + " " + card_name)

        results.append({
            "date": year_month,
            "card_name": card_name,
            "card_ids": card_ids,
            "bonus_points": bonus_points,
            "bonus_currency": bonus_currency,
            "annual_fee": annual_fee,
            "min_spend": min_spend,
            "min_spend_months": min_spend_months,
            "section": current_section,
            "rank": rank,
        })

    return results


# ── Build Trend Database ─────────────────────────────────────────────

def build_trends(quick: bool = False, verbose: bool = True) -> dict[str, CardTrend]:
    """
    Scrape all Wayback Machine snapshots and build trend database.

    Args:
        quick: If True, only scrape last 12 months.
    """
    if verbose:
        print("=" * 70)
        print("  Historical Trend Builder — Wayback Machine → DoC")
        print("=" * 70)

    # Get snapshot list
    if verbose:
        print("\n[1] Fetching Wayback Machine snapshot list...")
    timestamps = get_wayback_snapshots()
    if verbose:
        print(f"    Found {len(timestamps)} monthly snapshots ({timestamps[0][:4]}-{timestamps[0][4:6]} to {timestamps[-1][:4]}-{timestamps[-1][4:6]})")

    if quick:
        timestamps = timestamps[-12:]
        if verbose:
            print(f"    Quick mode: using last {len(timestamps)} snapshots")

    # Parse each snapshot
    all_data: list[dict] = []
    if verbose:
        print(f"\n[2] Parsing {len(timestamps)} snapshots...")

    import time
    for i, ts in enumerate(timestamps):
        year_month = f"{ts[:4]}-{ts[4:6]}"
        if verbose:
            print(f"    [{i+1}/{len(timestamps)}] {year_month}...", end=" ", flush=True)
        try:
            entries = parse_wayback_snapshot(ts)
            all_data.extend(entries)
            if verbose:
                print(f"{len(entries)} cards")
            # Rate-limit: pause between requests to avoid Wayback Machine throttling
            if i < len(timestamps) - 1:
                time.sleep(2)
        except Exception as e:
            if verbose:
                print(f"ERROR: {e}")

    if verbose:
        print(f"\n    Total data points: {len(all_data)}")

    # Group by card name (normalized)
    if verbose:
        print("\n[3] Building card trends...")

    card_trends: dict[str, CardTrend] = {}

    for entry in all_data:
        # Normalize card name for grouping
        key = entry["card_name"].lower().strip()
        key = re.sub(r'\s+', ' ', key)

        if key not in card_trends:
            card_trends[key] = CardTrend(
                card_name=entry["card_name"],
                card_ids=entry["card_ids"],
                data_points=[],
            )

        # Merge card_ids
        for cid in entry["card_ids"]:
            if cid not in card_trends[key].card_ids:
                card_trends[key].card_ids.append(cid)

        card_trends[key].data_points.append(BonusDataPoint(
            date=entry["date"],
            bonus_points=entry["bonus_points"],
            bonus_currency=entry["bonus_currency"],
            annual_fee=entry["annual_fee"],
            min_spend=entry["min_spend"],
            min_spend_months=entry["min_spend_months"],
            card_name=entry["card_name"],
            section=entry["section"],
            rank=entry["rank"],
        ))

    if verbose:
        print(f"    Unique cards tracked: {len(card_trends)}")
        at_high = sum(1 for t in card_trends.values() if t.is_at_high and len(t.data_points) > 2)
        print(f"    Currently at all-time high: {at_high}")

    # Save to file
    save_trends(card_trends)
    if verbose:
        print(f"\n    Saved to {TRENDS_FILE}")

    return card_trends


def save_trends(trends: dict[str, CardTrend]):
    """Save trends to JSON file."""
    data = {}
    for key, trend in trends.items():
        data[key] = {
            "card_name": trend.card_name,
            "card_ids": trend.card_ids,
            "data_points": [asdict(dp) for dp in trend.data_points],
        }
    with open(TRENDS_FILE, "w") as f:
        json.dump(data, f, indent=2)


def _clean_data_points(points: list[BonusDataPoint]) -> list[BonusDataPoint]:
    """Scrub noise from raw observations before plotting.

    Problems in the raw `bonus_trends.json`:
      1. Duplicate same-month observations (daily_refresh.py appends on every run).
      2. Unit-mismatch oscillation — Marriott Boundless shows
         `5 (nights)` vs `50000 (points)` alternating, because DoC sometimes
         advertises the bonus in nights and sometimes in points.
      3. Tiny point counts like 5 or 3 that are obviously a nights reading
         (mis-parsed) when the card's normal range is 50K-200K.
      4. MULTIPLE CONCURRENT OFFERS at the same date — e.g. Amex Platinum
         listed with both 150K (public) and 100K (welcome) in 2023-05.
         Treating those as separate time-series points makes the chart
         zig-zag every month.

    This function:
      - Sorts by date.
      - Drops obvious unit-mismatch outliers (small value when normal is ≥1000).
      - Groups by date (YYYY-MM granularity) and keeps the MAX bonus per
        date — the highest offer seen that month is the one savvy users
        could have grabbed.
      - Collapses consecutive identical bonus values into a single "start"
        point so a flat stretch shows as one event, not repeated dots.
    """
    if not points:
        return points

    # Sort chronologically
    pts = sorted(points, key=lambda dp: dp.date or "")

    # Drop unit-mismatch outliers
    max_pts = max((dp.bonus_points or 0) for dp in pts)
    if max_pts >= 1000:
        pts = [dp for dp in pts if (dp.bonus_points or 0) >= 100]

    # Group by date → keep the single highest-bonus record per date.
    # Concurrent-offer variants at the same date should collapse to one point.
    by_date: dict[str, BonusDataPoint] = {}
    for dp in pts:
        d = dp.date or ""
        if d not in by_date or (dp.bonus_points or 0) > (by_date[d].bonus_points or 0):
            by_date[d] = dp
    pts = [by_date[d] for d in sorted(by_date.keys())]

    # Collapse consecutive identical values. Keeps the EARLIEST date for
    # each run so the time-line reflects change events, not re-scrape noise.
    collapsed = []
    for dp in pts:
        if collapsed and collapsed[-1].bonus_points == dp.bonus_points \
                and collapsed[-1].bonus_currency == dp.bonus_currency:
            continue
        collapsed.append(dp)

    return collapsed


def load_trends() -> dict[str, CardTrend]:
    """Load trends from JSON file. Scrubs noise via _clean_data_points."""
    if not os.path.exists(TRENDS_FILE):
        return {}
    with open(TRENDS_FILE, "r") as f:
        data = json.load(f)
    trends = {}
    for key, d in data.items():
        raw_points = [BonusDataPoint(**dp) for dp in d["data_points"]]
        trends[key] = CardTrend(
            card_name=d["card_name"],
            card_ids=d["card_ids"],
            data_points=_clean_data_points(raw_points),
        )
    return trends


# ── Query Trends ─────────────────────────────────────────────────────

def find_card_trend(query: str, trends: dict[str, CardTrend] | None = None) -> CardTrend | None:
    """Find a card's trend by name or card_id (fuzzy match)."""
    if trends is None:
        trends = load_trends()
    if not trends:
        return None

    query_lower = query.lower()

    # Exact key match
    if query_lower in trends:
        return trends[query_lower]

    # Card ID match
    for trend in trends.values():
        if query_lower in trend.card_ids:
            return trend

    # Fuzzy name match
    for key, trend in trends.items():
        if query_lower in key or key in query_lower:
            return trend

    # Partial match
    for key, trend in trends.items():
        if any(word in key for word in query_lower.split() if len(word) > 3):
            return trend

    return None


def get_trend_context(card_name: str, trends: dict[str, CardTrend] | None = None) -> str:
    """Get a natural language trend summary for RAG context injection."""
    trend = find_card_trend(card_name, trends)
    if not trend or len(trend.data_points) < 2:
        return ""

    curr = trend.current_bonus
    high = trend.all_time_high
    avg = trend.average_bonus
    n = len(trend.data_points)

    if trend.is_at_high:
        verdict = "APPLY NOW — current bonus is at ALL-TIME HIGH."
    elif curr and high and curr >= high * 0.9:
        verdict = "Good time to apply — bonus is near all-time high."
    elif curr and avg and curr > avg:
        verdict = "Above average bonus — decent time to apply."
    else:
        verdict = "Below average bonus — consider waiting for a higher offer."

    return (
        f"[Trend] {trend.card_name}: Current bonus {curr:,} | "
        f"All-time high: {high:,} | Average: {avg:,.0f} | "
        f"Based on {n} observations since {trend.data_points[0].date}. "
        f"{verdict}"
    )


# ── CLI ───────────────────────────────────────────────────────────────

def cli():
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python historical_trends.py build          # Scrape all snapshots (~10 min)")
        print("  python historical_trends.py build --quick  # Last 12 months only (~2 min)")
        print("  python historical_trends.py show <card>    # Show trend for a card")
        print("  python historical_trends.py summary        # All cards summary")
        return

    cmd = sys.argv[1]

    if cmd == "build":
        quick = "--quick" in sys.argv
        build_trends(quick=quick)

    elif cmd == "show":
        query = " ".join(sys.argv[2:])
        trends = load_trends()
        if not trends:
            print("No trend data. Run 'build' first.")
            return
        trend = find_card_trend(query, trends)
        if not trend:
            print(f"No trend found for '{query}'")
            return
        print(f"\n  {trend.card_name}")
        print(f"  Card IDs: {trend.card_ids}")
        print(f"  {trend.summary()}")
        print(f"\n  {'Date':<10s} {'Bonus':<15s} {'Fee':<10s} {'Spend':<15s} {'Rank'}")
        print(f"  {'-'*55}")
        for dp in trend.data_points:
            bonus = f"{dp.bonus_points:,} {dp.bonus_currency}"
            fee = f"${dp.annual_fee:.0f}" if dp.annual_fee is not None else "?"
            spend = f"${dp.min_spend:,.0f}" if dp.min_spend else "?"
            print(f"  {dp.date:<10s} {bonus:<15s} {fee:<10s} {spend:<15s} #{dp.rank}")
        print(f"\n  {get_trend_context(query, trends)}")

    elif cmd == "summary":
        trends = load_trends()
        if not trends:
            print("No trend data. Run 'build' first.")
            return

        # Sort by number of data points descending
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
            print(f"  {trend.card_name:<45s} {curr:<10s} {high:<10s} {avg:<10s} {len(trend.data_points):<5d} {status}")

    else:
        print(f"Unknown command: {cmd}")


if __name__ == "__main__":
    cli()
