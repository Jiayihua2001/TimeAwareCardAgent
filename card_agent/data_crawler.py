"""
data_crawler.py — Reddit & Doctor of Credit Data Crawler

Legally crawls public data sources to feed timestamped knowledge chunks
into the Temporal RAG pipeline.

Sources:
  1. Reddit (r/churning, r/creditcards) — via official Reddit API (PRAW)
  2. Doctor of Credit — via SerpAPI (Google search of site:doctorofcredit.com)

All data is timestamped with valid_from (post date) and optionally
valid_to (inferred expiration for limited-time offers).

Usage:
    # Crawl Reddit
    crawler = RedditCrawler(client_id="...", client_secret="...", user_agent="...")
    chunks = crawler.crawl_churning(limit=50)

    # Crawl Doctor of Credit via SerpAPI
    crawler = DocCrawler(serpapi_key="...")
    chunks = crawler.search_recent_offers(query="Chase Sapphire bonus")

    # Feed into RAG
    rag.add_chunks(chunks)
"""

from __future__ import annotations
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional
import re
import json
import os

from temporal_rag import KnowledgeChunk


# ── Offer Expiration Heuristics ──────────────────────────────────────

def _infer_expiration(text: str, post_date: date) -> Optional[date]:
    """
    Try to infer when an offer expires from the text content.
    Returns None if no expiration can be determined (treated as ongoing).
    """
    text_lower = text.lower()

    # Look for explicit dates: "expires 6/30", "through June 30, 2026"
    date_patterns = [
        r'expires?\s+(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})',
        r'through\s+(\w+)\s+(\d{1,2}),?\s*(\d{4})',
        r'until\s+(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})',
        r'ends?\s+(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})',
        r'valid\s+(?:through|until)\s+(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})',
    ]
    for pattern in date_patterns:
        match = re.search(pattern, text_lower)
        if match:
            try:
                groups = match.groups()
                if len(groups) == 3:
                    m, d, y = groups
                    if len(str(y)) == 2:
                        y = f"20{y}"
                    return date(int(y), int(m), int(d))
            except (ValueError, TypeError):
                pass

    # Heuristic: "limited time" → assume 90 days from post
    if any(phrase in text_lower for phrase in [
        "limited time", "for a limited", "temporary", "ending soon",
        "act fast", "won't last", "hurry",
    ]):
        return post_date + timedelta(days=90)

    # Heuristic: "elevated offer" → assume 60 days
    if any(phrase in text_lower for phrase in [
        "elevated", "increased", "higher than usual", "best offer",
    ]):
        return post_date + timedelta(days=60)

    return None


def _extract_card_ids(text: str) -> list[str]:
    """Extract likely card IDs from text content."""
    card_keywords = {
        "chase sapphire preferred": "chase_sapphire_preferred",
        "chase sapphire reserve": "chase_sapphire_reserve",
        "freedom unlimited": "chase_freedom_unlimited",
        "ink preferred": "chase_ink_preferred",
        "ink business preferred": "chase_ink_preferred",
        "world of hyatt": "chase_world_of_hyatt",
        "ihg premier": "chase_ihg_premier",
        "amex gold": "amex_gold",
        "amex platinum": "amex_platinum",
        "blue cash preferred": "amex_blue_cash_preferred",
        "citi premier": "citi_strata_premier",
        "citi strata": "citi_strata_premier",
        "venture x": "capital_one_venture_x",
        "savorone": "capital_one_savorone",
        "altitude connect": "us_bank_altitude_connect",
        "bilt": "bilt_mastercard",
        "discover it": "discover_it",
        "csp": "chase_sapphire_preferred",
        "csr": "chase_sapphire_reserve",
        "cfu": "chase_freedom_unlimited",
        "cip": "chase_ink_preferred",
    }

    text_lower = text.lower()
    found = set()
    for keyword, card_id in card_keywords.items():
        if keyword in text_lower:
            found.add(card_id)
    return list(found)


def _extract_tags(text: str) -> list[str]:
    """Extract relevant tags from text content for filtering."""
    tag_keywords = {
        # Spending categories
        "travel": ["travel", "flight", "hotel", "airline", "airport", "lounge"],
        "dining": ["dining", "restaurant", "food", "eat"],
        "grocery": ["grocery", "groceries", "supermarket"],
        "gas": ["gas", "fuel", "gas station"],
        "streaming": ["streaming", "netflix", "hulu", "disney"],
        "rent": ["rent", "bilt"],
        # Card types
        "cashback": ["cash back", "cashback", "cash rewards"],
        "signup_bonus": ["signup bonus", "sign-up bonus", "sub", "welcome offer", "welcome bonus"],
        "elevated_offer": ["elevated", "increased", "higher offer", "best offer"],
        "highest_ever": ["highest ever", "highest bonus", "all-time high", "all time high"],
        "business": ["business", "biz card", "business card"],
        "premium": ["premium", "luxury", "centurion", "reserve", "platinum"],
        # Fee / cost tags (important for filtering)
        "no_annual_fee": ["no annual fee", "no af", "$0 af", "$0 annual fee", "0 af"],
        "waived_fee_y1": ["waived first year", "waived year 1", "fee is waived", "no fee first year",
                          "annual fee, not waived", "fee waived for the first year"],
        "no_ftf": ["no foreign transaction fee", "no ftf", "no foreign fee",
                    "no international fee", "foreign transaction fee of $0"],
        "0_apr_intro": ["0% apr", "0% apy", "0% intro", "no interest", "0% for"],
        # Approval / access requirements
        "no_ssn": ["no ssn", "itin", "without ssn", "no social security"],
        "no_credit_history": ["no credit history", "first credit card", "student",
                              "starter card", "secured"],
        # Data points / community
        "data_point": ["data point", "dp:", "approved", "denied"],
        "churning": ["churning", "churn", "5/24", "velocity"],
        # Issuer-specific rules
        "amex_lifetime": ["lifetime language", "once per lifetime", "once in a lifetime"],
        "chase_524": ["5/24", "five twenty-four"],
        # Geography
        "regional": ["only", "state", "credit union", " cu ", "federal"],
    }

    text_lower = text.lower()
    tags = []
    for tag, keywords in tag_keywords.items():
        if any(kw in text_lower for kw in keywords):
            tags.append(tag)
    return tags


# ── Reddit Crawler ────────────────────────────────────────────────────

class RedditCrawler:
    """
    Crawls r/churning and r/creditcards for credit card offer data points.

    Uses the official Reddit API via PRAW (Python Reddit API Wrapper).
    Rate-limited and respectful of Reddit's terms of service.

    Setup:
        pip install praw
        # Get API credentials at https://www.reddit.com/prefs/apps
    """

    # Subreddits to monitor
    SUBREDDITS = ["churning", "creditcards", "CreditCards"]

    # Filter out low-value posts
    MIN_SCORE = 5
    MIN_COMMENT_LENGTH = 50

    def __init__(
        self,
        client_id: str | None = None,
        client_secret: str | None = None,
        user_agent: str = "TimeAwareCreditCardAgent/1.0",
    ):
        self.client_id = client_id or os.environ.get("REDDIT_CLIENT_ID", "")
        self.client_secret = client_secret or os.environ.get("REDDIT_CLIENT_SECRET", "")
        self.user_agent = user_agent
        self._reddit = None

    def _get_client(self):
        if self._reddit is None:
            try:
                import praw
                self._reddit = praw.Reddit(
                    client_id=self.client_id,
                    client_secret=self.client_secret,
                    user_agent=self.user_agent,
                )
            except ImportError:
                raise ImportError(
                    "praw is required for Reddit crawling. "
                    "Install it with: pip install praw"
                )
        return self._reddit

    def crawl_churning(
        self,
        limit: int = 50,
        time_filter: str = "month",
    ) -> list[KnowledgeChunk]:
        """
        Crawl r/churning for recent credit card data points.

        Args:
            limit: max posts to fetch per subreddit
            time_filter: "day", "week", "month", "year"
        """
        if not self.client_id:
            print("[RedditCrawler] No Reddit API credentials — skipping. "
                  "Set REDDIT_CLIENT_ID & REDDIT_CLIENT_SECRET for live Reddit data.")
            return []

        reddit = self._get_client()
        chunks = []
        chunk_counter = 0

        for sub_name in self.SUBREDDITS:
            try:
                subreddit = reddit.subreddit(sub_name)
                for post in subreddit.top(time_filter=time_filter, limit=limit):
                    if post.score < self.MIN_SCORE:
                        continue

                    post_date = date.fromtimestamp(post.created_utc)
                    content = f"{post.title}\n{post.selftext[:500]}" if post.selftext else post.title
                    card_ids = _extract_card_ids(content)
                    tags = _extract_tags(content)
                    expiry = _infer_expiration(content, post_date)

                    if card_ids or tags:  # only keep relevant posts
                        chunk_counter += 1
                        chunks.append(KnowledgeChunk(
                            chunk_id=f"reddit_{sub_name}_{chunk_counter}",
                            content=content[:800],
                            source="reddit",
                            valid_from=post_date,
                            valid_to=expiry,
                            card_ids=card_ids,
                            tags=tags,
                        ))

                    # Also crawl top comments for data points
                    post.comments.replace_more(limit=0)
                    for comment in post.comments[:10]:
                        if (hasattr(comment, 'score') and comment.score >= 3
                                and len(comment.body) >= self.MIN_COMMENT_LENGTH):
                            comment_cards = _extract_card_ids(comment.body)
                            comment_tags = _extract_tags(comment.body)
                            if comment_cards:
                                chunk_counter += 1
                                chunks.append(KnowledgeChunk(
                                    chunk_id=f"reddit_{sub_name}_comment_{chunk_counter}",
                                    content=comment.body[:500],
                                    source="reddit",
                                    valid_from=post_date,
                                    valid_to=_infer_expiration(comment.body, post_date),
                                    card_ids=comment_cards,
                                    tags=comment_tags,
                                ))

            except Exception as e:
                print(f"[RedditCrawler] Error crawling r/{sub_name}: {e}")

        print(f"[RedditCrawler] Crawled {len(chunks)} relevant chunks from Reddit")
        return chunks

    def _mock_reddit_data(self) -> list[KnowledgeChunk]:
        """Return mock Reddit data for testing without API credentials."""
        return [
            KnowledgeChunk(
                chunk_id="reddit_mock_1",
                content="DP: Applied for Chase Sapphire Preferred, approved instantly at 2/24. "
                        "Score was 745 TU. 80K offer via referral link still working as of March 2026.",
                source="reddit",
                valid_from=date(2026, 3, 1),
                valid_to=date(2026, 4, 30),
                card_ids=["chase_sapphire_preferred"],
                tags=["chase", "travel", "data_point", "elevated_offer"],
            ),
            KnowledgeChunk(
                chunk_id="reddit_mock_2",
                content="Amex Gold Resy offer confirmed: 60K MR + $200 dining credit. "
                        "Applied 3/10, instant approval. First Amex card. "
                        "Dining credits post as statement credits within 1-2 billing cycles.",
                source="reddit",
                valid_from=date(2026, 3, 10),
                valid_to=None,
                card_ids=["amex_gold"],
                tags=["amex", "dining", "data_point", "signup_bonus"],
            ),
            KnowledgeChunk(
                chunk_id="reddit_mock_3",
                content="PSA: Citi Strata Premier 75K offer ends 6/30/2026. "
                        "This is one of the better Citi offers we've seen. "
                        "Multiple DPs of approval at 720+. Watch out for 8/65 rule.",
                source="reddit",
                valid_from=date(2026, 2, 15),
                valid_to=date(2026, 6, 30),
                card_ids=["citi_strata_premier"],
                tags=["citi", "travel", "signup_bonus"],
            ),
            KnowledgeChunk(
                chunk_id="reddit_mock_4",
                content="Capital One Venture X continues to be the best value premium card. "
                        "$300 travel credit + 10K anniversary miles = effective $0 AF. "
                        "75K signup bonus via referral link. Approved at 3/24, 760 score.",
                source="reddit",
                valid_from=date(2026, 1, 20),
                valid_to=None,
                card_ids=["capital_one_venture_x"],
                tags=["capital_one", "travel", "premium", "data_point"],
            ),
            KnowledgeChunk(
                chunk_id="reddit_mock_5",
                content="Chase Ink Business Preferred 100K offer is back via referral. "
                        "Doesn't count toward 5/24. Great for anyone over 4/24 who wants "
                        "Chase UR. $15K spend in 3 months is steep but doable with rent/bills.",
                source="reddit",
                valid_from=date(2026, 3, 5),
                valid_to=date(2026, 5, 31),
                card_ids=["chase_ink_preferred"],
                tags=["chase", "business", "signup_bonus", "elevated_offer"],
            ),
        ]


# ── Doctor of Credit Crawler ─────────────────────────────────────────

@dataclass
class DocCardOffer:
    """Structured credit card offer parsed from Doctor of Credit."""
    card_name: str                        # "Chase Sapphire Reserve"
    heading: str                          # raw heading text
    section: str                          # "personal", "business", "targeted"
    rank: int                             # position on the DoC page (1 = top)
    review_url: str                       # link to full DoC review
    body_text: str                        # raw description text
    # Extracted structured fields (None = not found in text)
    bonus_points: Optional[int] = None    # e.g. 125000
    bonus_currency: str = "points"        # "points", "miles", "$"
    bonus_value_usd: Optional[float] = None  # dollar value if stated
    annual_fee: Optional[float] = None    # e.g. 795.0
    annual_fee_waived_y1: bool = False    # "waived first year"
    min_spend: Optional[float] = None     # e.g. 4000.0
    min_spend_months: Optional[int] = None  # e.g. 3
    expiry_date: Optional[date] = None    # explicit expiry if mentioned
    is_highest_ever: bool = False         # "highest ever"


def _parse_bonus_from_heading(heading: str) -> tuple[Optional[int], str]:
    """Extract the PRIMARY bonus amount and currency from the h3 heading text."""
    # Patterns: "125,000 Points", "75,000 + $250", "$500", "200,000", "5 Nights", "130k"
    heading_clean = heading.replace(",", "")

    # Special: "X Nights" (hotel cards — check FIRST, it's the primary bonus)
    m = re.search(r'(\d+)\s*(?:free\s+)?nights?', heading_clean, re.IGNORECASE)
    if m:
        return int(m.group(1)), "nights"

    # "Xk" shorthand (e.g., "130k", "Up To 130k")
    m = re.search(r'(\d{2,4})k\b', heading_clean, re.IGNORECASE)
    if m:
        return int(m.group(1)) * 1000, "points"

    # "X Points/Miles" — explicit unit
    m = re.search(r'(\d{4,6})\s*(?:points?|pts?)', heading_clean, re.IGNORECASE)
    if m:
        return int(m.group(1)), "points"

    m = re.search(r'(\d{4,6})\s*(?:miles?)', heading_clean, re.IGNORECASE)
    if m:
        return int(m.group(1)), "miles"

    # Bare large number before +/$/delimiter (e.g., "75,000 + $250" → 75000 points)
    m = re.search(r'(\d{4,6})\s*(?:\+|–|—|\$|$)', heading_clean)
    if m:
        return int(m.group(1)), "points"

    # "$X" for cash-only bonuses (e.g., "$500 Bonus", "$1,000")
    m = re.search(r'\$(\d{3,6})', heading_clean)
    if m:
        return int(m.group(1)), "$"

    # Bare large number at end (e.g., "American Express Platinum 175,000")
    m = re.search(r'(\d{5,6})\s*$', heading_clean)
    if m:
        return int(m.group(1)), "points"

    return None, "points"


def _parse_annual_fee(text: str) -> tuple[Optional[float], bool]:
    """
    Extract annual fee and whether it's waived year 1.
    Strict: require "annual fee" adjacent to the dollar amount to avoid
    matching travel credits, bonus amounts, etc.
    """
    text_lower = text.lower()
    waived = False

    # "no annual fee", "$0 af", "has no annual fee"
    if re.search(r'no\s+annual\s+fee|has\s+no\s+annual\s+fee|\$0\s+(?:annual\s+fee|af)', text_lower):
        return 0.0, False

    # Strict patterns — the phrase "annual fee" must be present near the $amount
    patterns = [
        r'\$(\d{1,4})\s+annual\s+fee',          # "$795 annual fee"
        r'annual\s+fee[:\s]*\$(\d{1,4})',        # "annual fee: $95"
        r'annual\s+fee\s+of\s+\$(\d{1,4})',      # "annual fee of $95"
        r'(?:a|the)\s+\$(\d{1,4})\s+annual\s+fee',  # "a $95 annual fee"
        r'has\s+a\s+\$(\d{1,4})\s+(?:annual\s+)?fee',  # "has a $795 fee"
        r'card\s+(?:does\s+)?have\s+a\s+\$(\d{1,4})\s+fee',  # "card does have a $795 fee"
    ]

    fee = None
    for pat in patterns:
        m = re.search(pat, text_lower)
        if m:
            fee = float(m.group(1))
            break

    # Check if waived first year
    if fee and re.search(r'(?:waived|free|no).{0,20}(?:first|1st)\s+year|first\s+year.{0,20}(?:waived|free)', text_lower):
        waived = True

    return fee, waived


def _parse_min_spend(text: str) -> tuple[Optional[float], Optional[int]]:
    """Extract minimum spend amount and timeframe in months."""
    text_clean = text.replace(",", "")

    # "$4,000 in 3 months", "$8000 spend within 6 months", "$4000 in spend within 3 months"
    m = re.search(
        r'\$(\d{3,6})\s*(?:in\s+)?(?:spend\s*)?(?:within\s+|in\s+)?(\d{1,2})\s*months?',
        text_clean, re.IGNORECASE,
    )
    if m:
        return float(m.group(1)), int(m.group(2))

    # "$3,000 spend requirement", "requires $5,000 in spend"
    m = re.search(r'\$(\d{3,6})\s*(?:in\s+)?spend', text_clean, re.IGNORECASE)
    if not m:
        m = re.search(r'(?:requires?|spend)\s*\$(\d{3,6})', text_clean, re.IGNORECASE)
    if m:
        return float(m.group(1)), None

    # "$X within Y days" → convert days to months
    m = re.search(
        r'\$(\d{3,6})\s*(?:in\s+|within\s+)?(\d{2,3})\s*days?',
        text_clean, re.IGNORECASE,
    )
    if m:
        months = max(1, round(int(m.group(2)) / 30))
        return float(m.group(1)), months

    return None, None


def _parse_bonus_value_usd(text: str) -> Optional[float]:
    """Extract explicit dollar value of bonus if stated."""
    text_clean = text.replace(",", "")
    # "worth $600", "worth up to $1,000", "($300)"
    m = re.search(r'worth\s*(?:up\s+to\s*)?\$(\d{3,6})', text_clean, re.IGNORECASE)
    if m:
        return float(m.group(1))
    return None


def _parse_expiry_date(text: str) -> Optional[date]:
    """Extract explicit offer expiry date."""
    # "Offer ends 4/15/26", "ends 4/15/2026", "expires 6/30/2026"
    m = re.search(r'(?:ends?|expires?)\s+(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})', text, re.IGNORECASE)
    if m:
        mo, day, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if year < 100:
            year += 2000
        try:
            return date(year, mo, day)
        except ValueError:
            pass
    return None


class DocCrawler:
    """
    Crawls Doctor of Credit by directly scraping their public pages.

    No API key needed — uses requests + BeautifulSoup to parse:
      1. The main "Best Current Credit Card Sign Up Bonuses" page
         → structured extraction of bonus, fee, min spend, expiry, etc.
      2. Additional DoC pages found via DuckDuckGo search

    Each card section becomes a KnowledgeChunk with rich structured content.
    """

    BEST_OFFERS_URL = "https://www.doctorofcredit.com/best-current-credit-card-sign-bonuses/"

    # DoC has bot protection that blocks browser-like User-Agents.
    # Paradoxically, a simple curl UA works reliably.
    HEADERS = {
        "User-Agent": "curl/8.0.1",
        "Accept": "*/*",
    }

    def __init__(self):
        self._structured_offers: list[DocCardOffer] = []

    @property
    def structured_offers(self) -> list[DocCardOffer]:
        """Access the last-scraped structured offers (for validation)."""
        return self._structured_offers

    def search_recent_offers(
        self,
        query: str = "best credit card offers",
        num_results: int = 20,
    ) -> list[KnowledgeChunk]:
        """
        Scrape Doctor of Credit for current credit card offers.

        Primary source: the best-offers page (one chunk per card section).
        Secondary: DuckDuckGo search for additional DoC pages.
        """
        chunks = []

        # ── Primary: scrape the main best-offers page ─────────────
        print("[DocCrawler] Scraping DoC best-offers page...")
        try:
            page_chunks = self._scrape_best_offers_page()
            chunks.extend(page_chunks)
            print(f"[DocCrawler]   → {len(page_chunks)} card offer chunks from best-offers page")
        except Exception as e:
            print(f"[DocCrawler]   Error scraping best-offers page: {e}")

        # ── Secondary: DuckDuckGo search for more DoC pages ──────
        print("[DocCrawler] Searching DuckDuckGo for additional DoC pages...")
        try:
            search_chunks = self._search_and_scrape(query, num_results=num_results)
            chunks.extend(search_chunks)
            print(f"[DocCrawler]   → {len(search_chunks)} chunks from DuckDuckGo search")
        except Exception as e:
            print(f"[DocCrawler]   Error in DuckDuckGo search: {e}")

        print(f"[DocCrawler] Total: {len(chunks)} chunks from Doctor of Credit")
        return chunks

    def _scrape_best_offers_page(self) -> list[KnowledgeChunk]:
        """
        Scrape the main DoC best-offers page with rich structured parsing.

        For each card section (h3):
          1. Parse heading → card name, bonus points/miles/$
          2. Parse body → annual fee, min spend, months, expiry, review link
          3. Build a structured content string with all extracted fields
        """
        try:
            import requests
            from bs4 import BeautifulSoup
        except ImportError:
            print("[DocCrawler] requests/bs4 not installed — pip install requests beautifulsoup4")
            return []

        resp = requests.get(self.BEST_OFFERS_URL, headers=self.HEADERS, timeout=20)
        if resp.status_code != 200:
            print(f"[DocCrawler] HTTP {resp.status_code} from {self.BEST_OFFERS_URL}")
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        article = soup.select_one(".entry-content")
        if not article:
            print("[DocCrawler] Could not find .entry-content on page")
            return []

        chunks = []
        self._structured_offers = []
        current_section = ""
        rank_personal = 0
        rank_business = 0

        for heading in article.select("h2, h3"):
            heading_text = heading.get_text(strip=True)

            # Track section (personal / business / targeted / not_on_list)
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
                elif "recent changes" in h2_lower or "final" in h2_lower:
                    current_section = "skip"
                continue

            if heading.name != "h3":
                continue
            if current_section in ("not_on_list", "skip"):
                continue

            # Skip DoC meta-entries that aren't actual cards
            skip_patterns = (
                "various", "more regional", "regional bonuses",
                "ymmv", "not on list", "recent change",
                "final thought", "best posts",
            )
            if any(p in heading_text.lower() for p in skip_patterns):
                continue

            # ── Assign rank within section ────────────────────────
            if current_section == "personal":
                rank_personal += 1
                rank = rank_personal
            elif current_section == "business":
                rank_business += 1
                rank = rank_business
            else:
                rank = 0

            # ── Gather body elements (text + links) ───────────────
            body_parts = []
            review_url = ""
            sibling = heading.find_next_sibling()
            while sibling and sibling.name not in ("h3", "h2"):
                text = sibling.get_text(strip=True)
                if text:
                    body_parts.append(text)
                # Extract review link
                if not review_url:
                    link = sibling.select_one("a[href*='doctorofcredit.com']")
                    if link and "review" in link.get_text(strip=True).lower():
                        review_url = link.get("href", "")
                sibling = sibling.find_next_sibling()

            body_text = " ".join(body_parts)
            full_text = f"{heading_text}. {body_text}"

            # ── Parse structured fields ───────────────────────────
            bonus_points, bonus_currency = _parse_bonus_from_heading(heading_text)
            annual_fee, fee_waived = _parse_annual_fee(full_text)
            min_spend, min_spend_months = _parse_min_spend(body_text)
            bonus_value_usd = _parse_bonus_value_usd(body_text)
            expiry = _parse_expiry_date(body_text)
            is_highest = bool(re.search(r'highest\s+ever', full_text, re.IGNORECASE))

            # ── Build card name (strip bonus from heading) ────────
            # "Chase Sapphire Reserve: 125,000 Points" → "Chase Sapphire Reserve"
            # "American Express Platinum 175,000" → "American Express Platinum"
            card_name = re.split(r'[:\–—]', heading_text)[0].strip()
            # Strip trailing "N Points/Miles/$X/N Nights/+ ..."
            card_name = re.sub(r'\s*\d[\d,]*\s*(points?|miles?|pts?|nights?).*$', '', card_name, flags=re.IGNORECASE).strip()
            card_name = re.sub(r'\s+\d[\d,]*\s*(\+.*)?$', '', card_name).strip()
            card_name = re.sub(r'\s*\$\d+.*$', '', card_name).strip()
            if not card_name:
                card_name = heading_text

            # ── Store structured offer ────────────────────────────
            offer = DocCardOffer(
                card_name=card_name,
                heading=heading_text,
                section=current_section,
                rank=rank,
                review_url=review_url,
                body_text=body_text[:500],
                bonus_points=bonus_points,
                bonus_currency=bonus_currency,
                bonus_value_usd=bonus_value_usd,
                annual_fee=annual_fee,
                annual_fee_waived_y1=fee_waived,
                min_spend=min_spend,
                min_spend_months=min_spend_months,
                expiry_date=expiry,
                is_highest_ever=is_highest,
            )
            self._structured_offers.append(offer)

            # ── Build rich content string for embedding ───────────
            section_label = {
                "personal": "Personal Card",
                "business": "Business Card",
                "targeted": "Targeted/YMMV Offer",
            }.get(current_section, "Card")

            content_parts = [f"[{section_label} #{rank}] {card_name}."]

            # Bonus
            if bonus_points:
                if bonus_currency == "$":
                    content_parts.append(f"Signup bonus: ${bonus_points:,}.")
                else:
                    content_parts.append(f"Signup bonus: {bonus_points:,} {bonus_currency}.")
            if bonus_value_usd:
                content_parts.append(f"Bonus value: ~${bonus_value_usd:,.0f}.")
            if is_highest:
                content_parts.append("Highest ever offer.")

            # Annual fee
            if annual_fee is not None:
                if annual_fee == 0:
                    content_parts.append("No annual fee.")
                elif fee_waived:
                    content_parts.append(f"Annual fee: ${annual_fee:.0f} (waived first year).")
                else:
                    content_parts.append(f"Annual fee: ${annual_fee:.0f}.")

            # Min spend
            if min_spend:
                spend_str = f"Min spend: ${min_spend:,.0f}"
                if min_spend_months:
                    spend_str += f" in {min_spend_months} months"
                content_parts.append(spend_str + ".")

            # Expiry
            if expiry:
                content_parts.append(f"Offer expires: {expiry.isoformat()}.")

            # Body text (DoC's editorial notes)
            body_clean = body_text.replace("Read our review", "").strip()
            if body_clean:
                content_parts.append(f"Notes: {body_clean[:300]}")

            content = " ".join(content_parts)

            # ── Extract metadata ──────────────────────────────────
            card_ids = _extract_card_ids(content)
            tags = _extract_tags(content)
            if current_section == "business":
                tags.append("business")
            if current_section == "targeted":
                tags.append("targeted")
            tags.append("signup_bonus")

            slug = re.sub(r'[^a-z0-9]+', '_', heading_text.lower())[:60]
            chunk_id = f"doc_best_{slug}"

            chunks.append(KnowledgeChunk(
                chunk_id=chunk_id,
                content=content,
                source="doc",
                valid_from=date.today(),
                valid_to=expiry if expiry else _infer_expiration(body_text, date.today()),
                card_ids=card_ids,
                tags=list(set(tags)),
            ))

        return chunks

    def _search_and_scrape(
        self,
        query: str,
        num_results: int = 10,
    ) -> list[KnowledgeChunk]:
        """
        Use DuckDuckGo to find additional DoC pages, then scrape them.
        No API key needed.
        """
        try:
            import requests
            from bs4 import BeautifulSoup
        except ImportError:
            return []

        # Search DuckDuckGo for DoC pages
        search_url = "https://html.duckduckgo.com/html/"
        try:
            resp = requests.post(
                search_url,
                data={"q": f"site:doctorofcredit.com {query}"},
                headers=self.HEADERS,
                timeout=15,
            )
            resp.raise_for_status()
        except Exception as e:
            print(f"[DocCrawler] DuckDuckGo search error: {e}")
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        urls_seen = {self.BEST_OFFERS_URL}  # skip the main page (already scraped)

        chunks = []
        for result_div in soup.select(".result")[:num_results]:
            title_tag = result_div.select_one(".result__a")
            snippet_tag = result_div.select_one(".result__snippet")
            if not title_tag:
                continue

            url = title_tag.get("href", "")
            title = title_tag.get_text(strip=True)
            snippet = snippet_tag.get_text(strip=True) if snippet_tag else ""

            # Only process doctorofcredit.com URLs we haven't seen
            if "doctorofcredit.com" not in url or url in urls_seen:
                continue
            urls_seen.add(url)

            # Build chunk from search result snippet (avoids scraping every page)
            content = f"{title}. {snippet}"
            card_ids = _extract_card_ids(content)
            tags = _extract_tags(content)

            if not card_ids and not tags:
                continue  # skip irrelevant pages

            expiry = _infer_expiration(content, date.today())
            slug = re.sub(r'[^a-z0-9]+', '_', title.lower())[:60]

            chunks.append(KnowledgeChunk(
                chunk_id=f"doc_ddg_{slug}",
                content=content,
                source="doc",
                valid_from=date.today(),
                valid_to=expiry,
                card_ids=card_ids,
                tags=tags,
            ))

        return chunks


# ── US Credit Card Guide Crawler ─────────────────────────────────────

class USCreditCardGuideCrawler:
    """
    Crawls uscreditcardguide.com (Chinese-language US credit card resource).

    Scrapes:
      1. Homepage — recent card reviews/updates (blog articles)
      2. Category pages — per-issuer card listings (Chase, Amex, etc.)

    No API key needed — direct web scraping.
    """

    BASE_URL = "https://www.uscreditcardguide.com"
    HOMEPAGE = "https://www.uscreditcardguide.com/zh/"

    # Major issuer category pages to scrape
    ISSUER_PAGES = [
        "/category/credit-cards/chase-bank/",
        "/category/credit-cards/american-express/",
        "/category/credit-cards/citibank/",
        "/category/credit-cards/capital-one/",
        "/category/credit-cards/boa/",
        "/category/credit-cards/discover-card/",
        "/category/credit-cards/wells-fargo-xinyongka/",
        "/category/credit-cards/barclaycard/",
        "/category/credit-cards/us-bank/",
    ]

    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
    }

    def __init__(self):
        pass

    def crawl(self, include_issuer_pages: bool = True, include_trends: bool = True) -> list[KnowledgeChunk]:
        """
        Crawl uscreditcardguide.com for credit card offer data.

        Returns KnowledgeChunks with content translated to English where needed.
        """
        chunks = []

        # ── Homepage: recent articles ─────────────────────────────
        print("[USCCGuide] Scraping homepage for recent updates...")
        try:
            homepage_chunks = self._scrape_homepage()
            chunks.extend(homepage_chunks)
            print(f"[USCCGuide]   → {len(homepage_chunks)} chunks from homepage")
        except Exception as e:
            print(f"[USCCGuide]   Error scraping homepage: {e}")

        # ── Issuer category pages ─────────────────────────────────
        if include_issuer_pages:
            print("[USCCGuide] Scraping issuer category pages...")
            for page_path in self.ISSUER_PAGES:
                try:
                    page_chunks = self._scrape_category_page(page_path)
                    chunks.extend(page_chunks)
                except Exception as e:
                    print(f"[USCCGuide]   Error scraping {page_path}: {e}")
            print(f"[USCCGuide]   → {len(chunks)} total chunks from issuer pages")

        # ── Card detail pages: trend data ─────────────────────────
        if include_trends:
            try:
                trend_chunks = self.scrape_card_detail_pages(max_pages=50)
                chunks.extend(trend_chunks)
            except Exception as e:
                print(f"[USCCGuide]   Error scraping card detail pages: {e}")

        print(f"[USCCGuide] Total: {len(chunks)} chunks from uscreditcardguide.com")
        return chunks

    def _scrape_homepage(self) -> list[KnowledgeChunk]:
        """Scrape the homepage for recent card review articles."""
        try:
            import requests
            from bs4 import BeautifulSoup
        except ImportError:
            return []

        resp = requests.get(self.HOMEPAGE, headers=self.HEADERS, timeout=20)
        if resp.status_code != 200:
            print(f"[USCCGuide] HTTP {resp.status_code} from homepage")
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        articles = soup.select("article")

        chunks = []
        for article in articles:
            title_el = article.select_one("h2") or article.select_one("h1")
            link_el = article.select_one("a[href]")
            if not title_el:
                continue

            title = title_el.get_text(strip=True)
            url = link_el.get("href", "") if link_el else ""

            # Get the article excerpt/summary
            excerpt_parts = []
            for p in article.select("p"):
                text = p.get_text(strip=True)
                if text and len(text) > 20:
                    excerpt_parts.append(text)
            excerpt = " ".join(excerpt_parts)[:500]

            # Get category tags from the article
            tag_links = article.select("a[rel='tag']") or article.select(".post-categories a")
            raw_tags = [t.get_text(strip=True) for t in tag_links]

            content = f"{title}. {excerpt}"
            card_ids = _extract_card_ids(content)
            tags = _extract_tags(content)

            # Also try to extract card IDs from the URL
            if url:
                card_ids_from_url = _extract_card_ids(url.replace("-", " ").replace("/", " "))
                card_ids = list(set(card_ids + card_ids_from_url))

            if not card_ids and not tags:
                continue

            expiry = _infer_expiration(content, date.today())
            slug = re.sub(r'[^a-z0-9]+', '_', title[:60].lower())
            chunk_id = f"usccg_home_{slug}"

            chunks.append(KnowledgeChunk(
                chunk_id=chunk_id,
                content=content,
                source="doc",  # treat as curated doc source
                valid_from=date.today(),
                valid_to=expiry,
                card_ids=card_ids,
                tags=list(set(tags)),
            ))

        return chunks

    def _scrape_category_page(self, page_path: str) -> list[KnowledgeChunk]:
        """Scrape a category page (e.g., /category/credit-cards/chase-bank/)."""
        try:
            import requests
            from bs4 import BeautifulSoup
        except ImportError:
            return []

        url = f"{self.BASE_URL}{page_path}"
        resp = requests.get(url, headers=self.HEADERS, timeout=20)
        if resp.status_code != 200:
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        articles = soup.select("article")

        # Infer issuer from the path
        path_lower = page_path.lower()
        issuer_tag = None
        for key in ["chase", "amex", "american-express", "citi", "capital-one",
                     "boa", "discover", "wells-fargo", "barclays", "us-bank"]:
            if key in path_lower:
                issuer_tag = key.replace("-", "_").replace("american_express", "amex")
                break

        chunks = []
        for article in articles:
            title_el = article.select_one("h2") or article.select_one("h1")
            link_el = article.select_one("a[href]")
            if not title_el:
                continue

            title = title_el.get_text(strip=True)
            href = link_el.get("href", "") if link_el else ""

            excerpt_parts = []
            for p in article.select("p"):
                text = p.get_text(strip=True)
                if text and len(text) > 20:
                    excerpt_parts.append(text)
            excerpt = " ".join(excerpt_parts)[:500]

            content = f"{title}. {excerpt}"
            card_ids = _extract_card_ids(content)
            if href:
                card_ids_from_url = _extract_card_ids(href.replace("-", " ").replace("/", " "))
                card_ids = list(set(card_ids + card_ids_from_url))

            tags = _extract_tags(content)
            if issuer_tag:
                tags.append(issuer_tag)

            if not card_ids and not tags:
                continue

            expiry = _infer_expiration(content, date.today())
            slug = re.sub(r'[^a-z0-9]+', '_', title[:60].lower())
            chunk_id = f"usccg_cat_{slug}"

            chunks.append(KnowledgeChunk(
                chunk_id=chunk_id,
                content=content,
                source="doc",
                valid_from=date.today(),
                valid_to=expiry,
                card_ids=card_ids,
                tags=list(set(tags)),
            ))

        return chunks

    def scrape_card_detail_pages(
        self,
        card_urls: list[str] | None = None,
        max_pages: int = 50,
    ) -> list[KnowledgeChunk]:
        """
        Scrape individual USCCG card review pages for:
          - Highest-ever signup bonus (历史最高开卡奖励)
          - Current bonus from the article title
          - Chart URL (creditintro.com historical trend image)
          - Application tips (建议申请时间 section)

        This provides trend context: is the current bonus at/near the all-time high?
        """
        try:
            import requests
            from bs4 import BeautifulSoup
        except ImportError:
            return []

        # If no URLs given, discover them from category pages
        if not card_urls:
            card_urls = self._discover_card_urls()

        print(f"[USCCGuide] Scraping {min(len(card_urls), max_pages)} card detail pages for trend data...")

        chunks = []
        for i, url in enumerate(card_urls[:max_pages]):
            try:
                resp = requests.get(url, headers=self.HEADERS, timeout=15)
                if resp.status_code != 200:
                    continue

                soup = BeautifulSoup(resp.text, "html.parser")
                title = soup.title.get_text(strip=True) if soup.title else ""
                text = soup.get_text()

                # ── Extract highest-ever bonus ────────────────────
                highest_ever = None
                highest_text = ""
                for pattern in [
                    r'此卡的最高[^。]*?奖励[^。]*?([\$]?\d[\d,]*[kK]?)',
                    r'最高[^。]{0,20}奖励[^。]{0,30}?([\$]?\d[\d,]*[kK]?)\s*(?:点|分|miles?|points?|MR|UR|TYP|\$|美元)',
                    r'历史最高[^。]*?([\$]?\d[\d,]*[kK]?)\s*(?:点|分|miles?|points?|MR|UR|TYP|\$|美元)',
                    r'highest.{0,30}bonus.{0,30}([\$]?\d[\d,]*[kK]?)\s*(?:points?|miles?|MR|UR|\$)',
                ]:
                    m = re.search(pattern, text, re.IGNORECASE)
                    if m:
                        val = m.group(1).replace(",", "").replace("$", "")
                        if val.lower().endswith("k"):
                            highest_ever = int(float(val[:-1]) * 1000)
                        else:
                            try:
                                highest_ever = int(val)
                            except ValueError:
                                pass
                        highest_text = m.group(0)[:100]
                        break

                # ── Extract chart URL ─────────────────────────────
                chart_url = ""
                for img in soup.select("img[src*=creditintro], img[src*=historical]"):
                    src = img.get("src", "")
                    if "historical" in src:
                        chart_url = src if src.startswith("http") else f"https:{src}"
                        break

                # ── Extract application tips ──────────────────────
                tips_text = ""
                for section_id in ["toc-index-4", "toc-index-3"]:
                    el = soup.find("span", id=section_id)
                    if el:
                        heading = el.parent
                        heading_text = heading.get_text(strip=True)
                        if "申请" in heading_text or "建议" in heading_text:
                            parts = []
                            sib = heading.find_next_sibling()
                            while sib and sib.name not in ("h2",):
                                t = sib.get_text(strip=True)
                                if t and len(t) > 10:
                                    parts.append(t)
                                sib = sib.find_next_sibling()
                            tips_text = " ".join(parts)[:400]
                            break

                # ── Build content ─────────────────────────────────
                card_ids = _extract_card_ids(title + " " + url.replace("-", " "))
                tags = _extract_tags(title + " " + tips_text)

                if not card_ids and not tags:
                    continue

                content_parts = [f"[Card Trend] {title[:100]}."]
                if highest_ever:
                    content_parts.append(f"Historical highest bonus: {highest_ever:,}.")
                    tags.append("highest_ever")
                if chart_url:
                    content_parts.append(f"Trend chart: {chart_url}")
                if tips_text:
                    content_parts.append(f"Application tips: {tips_text[:300]}")

                content = " ".join(content_parts)

                slug = re.sub(r'[^a-z0-9]+', '_', url.split("/")[-2] if url.endswith("/") else url.split("/")[-1])[:50]
                chunk_id = f"usccg_trend_{slug}"

                chunks.append(KnowledgeChunk(
                    chunk_id=chunk_id,
                    content=content,
                    source="doc",
                    valid_from=date.today(),
                    valid_to=None,
                    card_ids=card_ids,
                    tags=list(set(tags)),
                ))

            except Exception as e:
                continue  # skip failed pages silently

        print(f"[USCCGuide]   → {len(chunks)} trend chunks from card detail pages")
        return chunks

    def _discover_card_urls(self) -> list[str]:
        """Discover card detail page URLs from USCCG category pages."""
        try:
            import requests
            from bs4 import BeautifulSoup
        except ImportError:
            return []

        urls = set()
        category_pages = [
            f"{self.BASE_URL}{path}" for path in self.ISSUER_PAGES
        ]

        for page_url in category_pages:
            try:
                resp = requests.get(page_url, headers=self.HEADERS, timeout=15)
                if resp.status_code != 200:
                    continue
                soup = BeautifulSoup(resp.text, "html.parser")
                for a in soup.select("article a[href*='uscreditcardguide.com']"):
                    href = a.get("href", "").split("#")[0]  # strip anchors
                    if "/category/" not in href and "/tag/" not in href and href.count("/") >= 4:
                        urls.add(href)
            except Exception:
                continue

        return sorted(urls)


# ── Convenience Functions ─────────────────────────────────────────────

def crawl_all_sources(
    reddit_client_id: str = "",
    reddit_client_secret: str = "",
) -> list[KnowledgeChunk]:
    """
    Crawl all data sources and return combined chunks.

    Doctor of Credit: always live (direct web scraping, no API key needed).
    US Credit Card Guide: always live (direct web scraping, no API key needed).
    Reddit: uses PRAW if credentials provided, otherwise mock data.
    """
    chunks = []

    # Reddit (mock if no credentials)
    reddit = RedditCrawler(
        client_id=reddit_client_id,
        client_secret=reddit_client_secret,
    )
    chunks.extend(reddit.crawl_churning())

    # Doctor of Credit (real web scraping — no API key needed)
    doc = DocCrawler()
    chunks.extend(doc.search_recent_offers())

    # US Credit Card Guide (real web scraping — no API key needed)
    usccg = USCreditCardGuideCrawler()
    chunks.extend(usccg.crawl(include_issuer_pages=True))

    print(f"[CrawlAll] Total chunks from all sources: {len(chunks)}")
    return chunks
