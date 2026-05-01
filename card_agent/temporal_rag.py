"""
temporal_rag.py — Temporal RAG Agent

Time-aware retrieval-augmented generation. Each knowledge chunk contains:
  - content (text): the SEMANTIC payload that gets embedded/compared via TF-IDF
    (e.g., "Chase Sapphire Preferred: 60K UR bonus, $4K spend in 3 months...")
  - valid_from / valid_to: METADATA timestamps used as hard filters BEFORE
    semantic ranking — expired offers are excluded, not down-ranked.

The embedding/similarity is computed on the text content only. Timestamps
are metadata filters, not part of the embedding vector.

For the prototype, we use TF-IDF cosine similarity on the content text.
Production version uses ChromaDB with real embeddings (see temporal_rag_chromadb.py).
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional
import math
import re
from collections import Counter


# ── Knowledge Chunk ────────────────────────────────────────────────────

@dataclass
class KnowledgeChunk:
    """A timestamped piece of knowledge in the retrieval store."""
    chunk_id: str
    content: str
    source: str              # "card_db", "reddit", "doc"
    valid_from: date
    valid_to: Optional[date] # None = still valid
    card_ids: list[str] = field(default_factory=list)  # related cards
    tags: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)

    def is_active(self, check_date: date | None = None) -> bool:
        d = check_date or date.today()
        if d < self.valid_from:
            return False
        if self.valid_to and d > self.valid_to:
            return False
        return True

    def age_days(self, ref_date: date | None = None) -> int:
        d = ref_date or date.today()
        return (d - self.valid_from).days


# ── Simple TF-IDF Similarity (no external deps) ───────────────────────

def _tokenize(text: str) -> list[str]:
    return re.findall(r'\w+', text.lower())


def _cosine_similarity(v1: dict, v2: dict) -> float:
    common = set(v1) & set(v2)
    if not common:
        return 0.0
    dot = sum(v1[k] * v2[k] for k in common)
    mag1 = math.sqrt(sum(v ** 2 for v in v1.values()))
    mag2 = math.sqrt(sum(v ** 2 for v in v2.values()))
    if mag1 == 0 or mag2 == 0:
        return 0.0
    return dot / (mag1 * mag2)


# ── Temporal RAG Engine ────────────────────────────────────────────────

class TemporalRAG:
    """
    Agent 2: Time-aware retrieval.

    Features:
    1. Temporal filtering — excludes expired chunks BEFORE semantic ranking
    2. Semantic similarity — TF-IDF cosine similarity on text content
    3. Time-decay ranking — recent info ranked higher (applied post-retrieval)
    4. Source weighting — curated DB > DoC > Reddit
    """

    # Source reliability weights
    SOURCE_WEIGHTS = {
        "card_db": 1.0,     # our curated database — most reliable
        "doc": 0.85,        # Doctor of Credit — very reliable
        "reddit": 0.65,     # Reddit — useful but noisy
    }

    # Time decay: half-life in days (older = less relevant)
    DECAY_HALF_LIFE = 30  # 30 days

    def __init__(self):
        self.chunks: list[KnowledgeChunk] = []

    def add_chunk(self, chunk: KnowledgeChunk):
        self.chunks.append(chunk)

    def add_chunks(self, chunks: list[KnowledgeChunk]):
        self.chunks.extend(chunks)

    def retrieve(
        self,
        query: str,
        check_date: date | None = None,
        top_k: int = 5,
        required_tags: list[str] | None = None,
        card_id_filter: str | None = None,
    ) -> list[tuple[KnowledgeChunk, float]]:
        """
        Retrieve the most relevant, currently-valid knowledge chunks.

        Returns: list of (chunk, score) tuples sorted by relevance.
        """
        d = check_date or date.today()
        query_tokens = Counter(_tokenize(query))

        results = []
        for chunk in self.chunks:
            # ── Step 1: TEMPORAL FILTER (hard cutoff) ──────────────
            if not chunk.is_active(d):
                continue  # expired — never reaches the planner

            # ── Step 2: Tag filter ─────────────────────────────────
            if required_tags:
                if not any(t in chunk.tags for t in required_tags):
                    continue

            # ── Step 3: Card ID filter ─────────────────────────────
            if card_id_filter and card_id_filter not in chunk.card_ids:
                continue

            # ── Step 4: Semantic similarity (on TEXT CONTENT only) ──
            # The embedding is computed on chunk.content, NOT on timestamps.
            # Timestamps were already used as hard filters in Step 1.
            chunk_tokens = Counter(_tokenize(chunk.content))
            semantic_score = _cosine_similarity(query_tokens, chunk_tokens)

            # ── Step 5: Time-decay weighting ───────────────────────
            age = chunk.age_days(d)
            decay = math.exp(-0.693 * age / self.DECAY_HALF_LIFE)  # exponential decay

            # ── Step 6: Source reliability weighting ───────────────
            source_weight = self.SOURCE_WEIGHTS.get(chunk.source, 0.5)

            # ── Combined score ─────────────────────────────────────
            final_score = semantic_score * 0.5 + decay * 0.3 + source_weight * 0.2

            results.append((chunk, final_score))

        # Sort by score descending
        results.sort(key=lambda x: x[1], reverse=True)
        return results[:top_k]

    def get_context_string(
        self,
        query: str,
        check_date: date | None = None,
        top_k: int = 5,
    ) -> str:
        """Retrieve and format as a string for LLM context injection."""
        results = self.retrieve(query, check_date, top_k)
        if not results:
            return "No relevant current offers found."

        lines = []
        for chunk, score in results:
            source_label = {
                "card_db": "📋 Card Database",
                "doc": "🌐 Doctor of Credit",
                "reddit": "💬 Reddit",
            }.get(chunk.source, chunk.source)
            valid_str = f"Valid: {chunk.valid_from}"
            if chunk.valid_to:
                valid_str += f" to {chunk.valid_to}"
            else:
                valid_str += " (ongoing)"
            lines.append(
                f"[{source_label}] ({valid_str})\n{chunk.content}\n"
            )
        return "\n".join(lines)


# ── Seed knowledge from card database ─────────────────────────────────

def build_rag_from_card_db() -> TemporalRAG:
    """Build the RAG store from our curated card database."""
    from card_database import load_card_database

    rag = TemporalRAG()
    cards = load_card_database()

    for card in cards:
        # Main card info chunk
        cats = ", ".join(f"{cat} ({mult}x)" for cat, mult in card.category_multipliers.items())
        content = (
            f"{card.name} (card_id: \"{card.card_id}\", issuer: {card.issuer.value}): "
            f"Signup bonus worth ~${card.signup_bonus_value_usd:,.0f} "
            f"(requires ${card.min_spend:,} spend in {card.min_spend_months} months). "
            f"Annual fee: ${card.annual_fee:.0f}"
            f"{' (waived year 1)' if card.annual_fee_waived_year1 else ''}. "
            f"Category multipliers: {cats}. "
            f"Base rate: {card.base_rate}x. "
            f"Point value: {card.point_value_cpp} cpp."
        )

        rag.add_chunk(KnowledgeChunk(
            chunk_id=f"card_{card.card_id}",
            content=content,
            source="card_db",
            valid_from=card.offer_valid_from,
            valid_to=card.offer_valid_to,
            card_ids=[card.card_id],
            tags=card.tags + [card.issuer.value.lower()],
        ))

    # ── Simulated Reddit/DoC data points ──────────────────────────
    # In production, these would come from Reddit API and SerpAPI scraping

    rag.add_chunk(KnowledgeChunk(
        chunk_id="reddit_csp_elevated_2026",
        content="Data point: Chase Sapphire Preferred increased offer to 80K UR "
                "points via referral links, seen starting March 2026. "
                "Standard offer remains 60K. Check referral links for elevated offer.",
        source="reddit",
        valid_from=date(2026, 3, 1),
        valid_to=date(2026, 4, 30),  # likely limited time
        card_ids=["chase_sapphire_preferred"],
        tags=["chase", "travel", "elevated_offer"],
    ))

    rag.add_chunk(KnowledgeChunk(
        chunk_id="doc_amex_gold_resy_2026",
        content="Amex Gold via Resy offer: 60K MR + $200 dining credit "
                "(total value ~$1400). Available through Resy.com link. "
                "This has been stable for months, no indication of going away soon.",
        source="doc",
        valid_from=date(2025, 6, 1),
        valid_to=None,
        card_ids=["amex_gold"],
        tags=["amex", "dining", "grocery"],
    ))

    rag.add_chunk(KnowledgeChunk(
        chunk_id="reddit_citi_premier_75k_2026",
        content="Citi Strata Premier 75K TYP offer confirmed active. "
                "Multiple approval data points at 720+ scores. "
                "Some reports of 65-day rule being enforced strictly.",
        source="reddit",
        valid_from=date(2026, 1, 15),
        valid_to=date(2026, 6, 30),
        card_ids=["citi_strata_premier"],
        tags=["citi", "travel"],
    ))

    rag.add_chunk(KnowledgeChunk(
        chunk_id="doc_venture_x_bonus_2026",
        content="Capital One Venture X still at 75K miles bonus. "
                "The annual $300 travel credit + 10K anniversary bonus "
                "makes the effective annual fee ~$0. Strong keeper card.",
        source="doc",
        valid_from=date(2025, 9, 1),
        valid_to=None,
        card_ids=["capital_one_venture_x"],
        tags=["capital_one", "travel", "premium"],
    ))

    # An EXPIRED offer to test temporal filtering
    rag.add_chunk(KnowledgeChunk(
        chunk_id="reddit_csp_100k_expired",
        content="Chase Sapphire Preferred 100K limited-time offer. "
                "This was the highest ever CSP offer!",
        source="reddit",
        valid_from=date(2024, 9, 1),
        valid_to=date(2024, 12, 31),  # EXPIRED
        card_ids=["chase_sapphire_preferred"],
        tags=["chase", "travel", "expired"],
    ))

    return rag
