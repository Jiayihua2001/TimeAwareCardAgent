"""
rag_pipeline.py — Complete RAG Workflow

Unified pipeline that connects all RAG components:

    1. INGEST:  card_database + data_crawler → KnowledgeChunks
    2. EMBED:   sentence-transformers → ChromaDB (persistent on disk)
    3. QUERY:   temporal-filtered semantic search with scoring
    4. REFRESH: incremental crawl → deduplicate → upsert new chunks

Usage:
    # Build the RAG store from scratch (card DB + crawled data)
    pipeline = RAGPipeline(persist_dir="./rag_store")
    pipeline.ingest_all()

    # Query
    results = pipeline.query("best travel card with high bonus")

    # Incremental refresh (re-crawl and add new data)
    pipeline.refresh()

    # CLI
    python rag_pipeline.py ingest          # Full ingest
    python rag_pipeline.py query "travel card bonus"
    python rag_pipeline.py refresh         # Crawl new data & upsert
    python rag_pipeline.py stats           # Show store statistics
"""

from __future__ import annotations
import json
import math
import os
import sys
from dataclasses import asdict
from datetime import date, datetime
from typing import Optional

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from temporal_rag import KnowledgeChunk

# ── Constants ─────────────────────────────────────────────────────────

DEFAULT_PERSIST_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "rag_store"
)
COLLECTION_NAME = "card_knowledge"
EMBEDDING_MODEL = "all-MiniLM-L6-v2"

SOURCE_WEIGHTS = {
    "card_db": 1.0,
    "doc": 0.85,
    "reddit": 0.65,
}
DECAY_HALF_LIFE = 30  # days


# ── RAG Pipeline ──────────────────────────────────────────────────────

class RAGPipeline:
    """
    Complete RAG workflow: ingest → embed → persist → query → refresh.

    Backed by ChromaDB (persistent on disk) + sentence-transformers.
    Falls back to TF-IDF if dependencies are unavailable.
    """

    def __init__(
        self,
        persist_dir: str = DEFAULT_PERSIST_DIR,
        embedding_model: str = EMBEDDING_MODEL,
        use_chromadb: bool = True,
    ):
        self.persist_dir = persist_dir
        self.embedding_model = embedding_model
        self._use_chromadb = use_chromadb
        self._embedder = None
        self._client = None
        self._collection = None
        self._chunks: dict[str, KnowledgeChunk] = {}  # chunk_id → chunk
        self._initialized = False

    # ── Lazy initialization ───────────────────────────────────────

    def _init_store(self):
        """Initialize ChromaDB + embedder lazily on first use."""
        if self._initialized:
            return

        if self._use_chromadb:
            try:
                import chromadb
                from sentence_transformers import SentenceTransformer

                os.makedirs(self.persist_dir, exist_ok=True)

                print(f"  Loading embedding model ({self.embedding_model})...")
                self._embedder = SentenceTransformer(self.embedding_model)

                print(f"  Opening ChromaDB store at {self.persist_dir}...")
                self._client = chromadb.PersistentClient(path=self.persist_dir)
                self._collection = self._client.get_or_create_collection(
                    name=COLLECTION_NAME,
                    metadata={"hnsw:space": "cosine"},
                )

                # Load existing chunk metadata from the collection
                self._load_existing_chunks()

                self._initialized = True
                print(f"  Store ready: {self._collection.count()} documents loaded.")
                return

            except ImportError as e:
                print(f"  [WARN] ChromaDB/sentence-transformers not available: {e}")
                print("  Falling back to in-memory TF-IDF mode.")
                self._use_chromadb = False

        # Fallback: in-memory TF-IDF (no persistence)
        self._initialized = True
        print("  Using in-memory TF-IDF mode (no persistence).")

    def _load_existing_chunks(self):
        """Rebuild _chunks dict from ChromaDB metadata on startup."""
        if not self._collection or self._collection.count() == 0:
            return

        result = self._collection.get(
            include=["documents", "metadatas"],
        )

        for i, chunk_id in enumerate(result["ids"]):
            meta = result["metadatas"][i]
            created_at = datetime.fromisoformat(meta["created_at"]) if meta.get("created_at") else datetime.now()
            self._chunks[chunk_id] = KnowledgeChunk(
                chunk_id=chunk_id,
                content=result["documents"][i],
                source=meta.get("source", "unknown"),
                valid_from=date.fromisoformat(meta["valid_from"]) if meta.get("valid_from") else date.today(),
                valid_to=date.fromisoformat(meta["valid_to"]) if meta.get("valid_to") else None,
                card_ids=json.loads(meta.get("card_ids", "[]")),
                tags=json.loads(meta.get("tags", "[]")),
                created_at=created_at,
            )

    # ── Ingestion ─────────────────────────────────────────────────

    def ingest_all(self, verbose: bool = True):
        """
        Full ingestion: crawl live data → deduplicate → embed → store.

        Sources:
          - Doctor of Credit (direct web scraping)
          - US Credit Card Guide (direct web scraping)
          - Reddit (PRAW if credentials set, otherwise skipped)
        """
        self._init_store()

        if verbose:
            print("\n" + "=" * 60)
            print("RAG PIPELINE: Full Ingestion")
            print("=" * 60)

        # ── Step 1: Crawl live sources ────────────────────────────
        if verbose:
            print("\n[1/2] Crawling live sources...")
        chunks = self._chunks_from_crawlers()
        if verbose:
            print(f"  → {len(chunks)} total chunks crawled")

        # ── Step 2: Deduplicate & embed ───────────────────────────
        if verbose:
            print("\n[2/2] Deduplicating and embedding...")
        before = len(chunks)
        chunks = self._deduplicate(chunks)
        if verbose:
            dupes = before - len(chunks)
            if dupes > 0:
                print(f"  → Removed {dupes} duplicate chunks")

        # ── Embed & store ─────────────────────────────────────────
        self._upsert_chunks(chunks, verbose=verbose)

        # ── Update trend database with current snapshot ───────────
        if verbose:
            print("\n  Updating bonus trend database...")
        try:
            from historical_trends import load_trends, save_trends, BonusDataPoint, CardTrend
            from data_crawler import DocCrawler
            crawler = DocCrawler()
            crawler._scrape_best_offers_page()
            offers = crawler.structured_offers

            trends = load_trends()
            today_str = date.today().strftime("%Y-%m")
            import re as _re
            new_points = 0
            for offer in offers:
                if not offer.bonus_points:
                    continue
                key = _re.sub(r'\s+', ' ', offer.card_name.lower().strip())
                if key not in trends:
                    from data_crawler import _extract_card_ids
                    trends[key] = CardTrend(
                        card_name=offer.card_name,
                        card_ids=_extract_card_ids(offer.heading + " " + offer.card_name),
                        data_points=[],
                    )
                # Only add if we don't already have this month
                existing_dates = {dp.date for dp in trends[key].data_points}
                if today_str not in existing_dates:
                    trends[key].data_points.append(BonusDataPoint(
                        date=today_str,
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
            if verbose:
                print(f"  → Added {new_points} new trend data points for {today_str}")
        except Exception as e:
            if verbose:
                print(f"  → Trend update skipped: {e}")

        if verbose:
            print(f"\n  Ingestion complete: {len(self._chunks)} total chunks in store.")
            self.print_stats()

    def _chunks_from_crawlers(self) -> list[KnowledgeChunk]:
        """Crawl Reddit and Doctor of Credit, return KnowledgeChunks."""
        from data_crawler import crawl_all_sources
        return crawl_all_sources()

    def _deduplicate(self, chunks: list[KnowledgeChunk]) -> list[KnowledgeChunk]:
        """Remove duplicates by chunk_id, keeping the most recent version."""
        seen: dict[str, KnowledgeChunk] = {}
        for chunk in chunks:
            if chunk.chunk_id not in seen:
                seen[chunk.chunk_id] = chunk
            else:
                # Keep the one with the later valid_from
                if chunk.valid_from > seen[chunk.chunk_id].valid_from:
                    seen[chunk.chunk_id] = chunk
        return list(seen.values())

    def _upsert_chunks(self, chunks: list[KnowledgeChunk], verbose: bool = True):
        """Embed and upsert chunks into the store."""
        if not chunks:
            return

        if self._use_chromadb and self._embedder and self._collection:
            # Batch embed
            contents = [c.content for c in chunks]
            if verbose:
                print(f"  Embedding {len(chunks)} chunks...")
            embeddings = self._embedder.encode(contents).tolist()

            ids = [c.chunk_id for c in chunks]
            metadatas = [
                {
                    "source": c.source,
                    "valid_from": c.valid_from.isoformat(),
                    "valid_to": c.valid_to.isoformat() if c.valid_to else "",
                    "card_ids": json.dumps(c.card_ids),
                    "tags": json.dumps(c.tags),
                    "created_at": c.created_at.isoformat(),
                }
                for c in chunks
            ]

            self._collection.upsert(
                ids=ids,
                embeddings=embeddings,
                documents=contents,
                metadatas=metadatas,
            )

        # Update local chunk map
        for c in chunks:
            self._chunks[c.chunk_id] = c

    # ── Refresh (incremental crawl + upsert) ──────────────────────

    def refresh(self, verbose: bool = True):
        """
        Incremental refresh: re-crawl external sources, deduplicate
        against existing chunks, and upsert only new/updated ones.
        """
        self._init_store()

        if verbose:
            print("\n" + "=" * 60)
            print("RAG PIPELINE: Incremental Refresh")
            print("=" * 60)
            print(f"  Existing chunks: {len(self._chunks)}")

        # Crawl fresh data
        if verbose:
            print("\n  Crawling external sources...")
        new_chunks = self._chunks_from_crawlers()

        if verbose:
            print(f"  → {len(new_chunks)} chunks crawled")

        # Filter to only genuinely new/updated chunks
        to_upsert = []
        for chunk in new_chunks:
            existing = self._chunks.get(chunk.chunk_id)
            if existing is None:
                # Brand new chunk
                to_upsert.append(chunk)
            elif chunk.content != existing.content or chunk.valid_from != existing.valid_from:
                # Content or date changed — update it
                to_upsert.append(chunk)

        if verbose:
            print(f"  → {len(to_upsert)} new/updated chunks to upsert")

        if to_upsert:
            self._upsert_chunks(to_upsert, verbose=verbose)

        if verbose:
            print(f"\n  Refresh complete: {len(self._chunks)} total chunks in store.")

    # ── Query ─────────────────────────────────────────────────────

    def query(
        self,
        query_text: str,
        check_date: date | None = None,
        top_k: int = 5,
        required_tags: list[str] | None = None,
        card_id_filter: str | None = None,
    ) -> list[tuple[KnowledgeChunk, float]]:
        """
        Retrieve the most relevant, currently-valid knowledge chunks.

        Pipeline:
            1. Temporal filter (hard cutoff — expired chunks never reach LLM)
            2. Semantic similarity (embedding cosine or TF-IDF)
            3. Time-decay weighting (recent info ranked higher)
            4. Source reliability weighting (card_db > doc > reddit)

        Returns: list of (chunk, combined_score) sorted by relevance.
        """
        self._init_store()
        d = check_date or date.today()

        if self._use_chromadb and self._embedder and self._collection:
            return self._query_chromadb(query_text, d, top_k, required_tags, card_id_filter)
        else:
            return self._query_tfidf(query_text, d, top_k, required_tags, card_id_filter)

    def _query_chromadb(
        self,
        query_text: str,
        check_date: date,
        top_k: int,
        required_tags: list[str] | None,
        card_id_filter: str | None,
    ) -> list[tuple[KnowledgeChunk, float]]:
        """ChromaDB-backed semantic search with post-filtering."""
        n_candidates = min(top_k * 4, max(len(self._chunks), 1))
        if n_candidates == 0:
            return []

        query_embedding = self._embedder.encode(query_text).tolist()
        results = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=n_candidates,
            include=["distances", "documents", "metadatas"],
        )

        scored = []
        for idx, chunk_id in enumerate(results["ids"][0]):
            chunk = self._chunks.get(chunk_id)
            if chunk is None:
                continue

            # Step 1: Temporal filter (hard cutoff)
            if not chunk.is_active(check_date):
                continue

            # Step 2: Tag filter
            if required_tags and not any(t in chunk.tags for t in required_tags):
                continue

            # Step 3: Card ID filter
            if card_id_filter and card_id_filter not in chunk.card_ids:
                continue

            # Step 4: Semantic similarity (cosine distance → similarity)
            distance = results["distances"][0][idx]
            semantic_score = max(0.0, 1.0 - distance)

            # Step 5: Time-decay
            age = chunk.age_days(check_date)
            decay = math.exp(-0.693 * age / DECAY_HALF_LIFE)

            # Step 6: Source weight
            source_weight = SOURCE_WEIGHTS.get(chunk.source, 0.5)

            # Combined score
            final_score = semantic_score * 0.5 + decay * 0.3 + source_weight * 0.2
            scored.append((chunk, final_score))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

    def _query_tfidf(
        self,
        query_text: str,
        check_date: date,
        top_k: int,
        required_tags: list[str] | None,
        card_id_filter: str | None,
    ) -> list[tuple[KnowledgeChunk, float]]:
        """TF-IDF fallback when ChromaDB is unavailable."""
        import re
        from collections import Counter

        def tokenize(text: str) -> list[str]:
            return re.findall(r'\w+', text.lower())

        def cosine_sim(v1: dict, v2: dict) -> float:
            common = set(v1) & set(v2)
            if not common:
                return 0.0
            dot = sum(v1[k] * v2[k] for k in common)
            mag1 = math.sqrt(sum(v ** 2 for v in v1.values()))
            mag2 = math.sqrt(sum(v ** 2 for v in v2.values()))
            if mag1 == 0 or mag2 == 0:
                return 0.0
            return dot / (mag1 * mag2)

        query_tokens = Counter(tokenize(query_text))
        scored = []

        for chunk in self._chunks.values():
            if not chunk.is_active(check_date):
                continue
            if required_tags and not any(t in chunk.tags for t in required_tags):
                continue
            if card_id_filter and card_id_filter not in chunk.card_ids:
                continue

            chunk_tokens = Counter(tokenize(chunk.content))
            semantic_score = cosine_sim(query_tokens, chunk_tokens)
            age = chunk.age_days(check_date)
            decay = math.exp(-0.693 * age / DECAY_HALF_LIFE)
            source_weight = SOURCE_WEIGHTS.get(chunk.source, 0.5)
            final_score = semantic_score * 0.5 + decay * 0.3 + source_weight * 0.2

            scored.append((chunk, final_score))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

    def get_context_string(
        self,
        query_text: str,
        check_date: date | None = None,
        top_k: int = 5,
    ) -> str:
        """Retrieve and format as a string for LLM context injection."""
        results = self.query(query_text, check_date, top_k)
        if not results:
            return "No relevant current offers found."

        lines = []
        for chunk, score in results:
            source_label = {
                "card_db": "Card Database",
                "doc": "Doctor of Credit",
                "reddit": "Reddit",
            }.get(chunk.source, chunk.source)
            valid_str = f"Valid: {chunk.valid_from}"
            if chunk.valid_to:
                valid_str += f" to {chunk.valid_to}"
            else:
                valid_str += " (ongoing)"
            lines.append(
                f"[{source_label}] ({valid_str}) [score: {score:.3f}]\n{chunk.content}\n"
            )
        return "\n".join(lines)

    # ── Statistics ─────────────────────────────────────────────────

    @property
    def chunks(self) -> list[KnowledgeChunk]:
        """Backward-compatible access as a list (used by orchestrator)."""
        return list(self._chunks.values())

    def print_stats(self, check_date: date | None = None):
        """Print store statistics."""
        d = check_date or date.today()
        total = len(self._chunks)
        active = sum(1 for c in self._chunks.values() if c.is_active(d))
        expired = total - active

        by_source = {}
        for c in self._chunks.values():
            by_source[c.source] = by_source.get(c.source, 0) + 1

        print(f"\n  RAG Store Statistics (as of {d}):")
        print(f"    Total chunks:   {total}")
        print(f"    Active:         {active}")
        print(f"    Expired:        {expired}")
        print(f"    By source:")
        for source, count in sorted(by_source.items()):
            print(f"      {source}: {count}")
        if self._use_chromadb and self._collection:
            print(f"    ChromaDB docs:  {self._collection.count()}")
            print(f"    Persist dir:    {self.persist_dir}")
        else:
            print(f"    Mode:           in-memory TF-IDF (no persistence)")
        print()


# ── Factory function (drop-in replacement for build_rag_from_card_db) ──

def build_rag_pipeline(
    persist_dir: str = DEFAULT_PERSIST_DIR,
    verbose: bool = True,
) -> RAGPipeline:
    """
    Build a fully-ingested RAG pipeline.

    If a persistent store already exists, it loads from disk instead of
    re-crawling and re-embedding everything.
    """
    pipeline = RAGPipeline(persist_dir=persist_dir)
    pipeline._init_store()

    # If the store already has data, skip full re-ingest
    if pipeline._chunks:
        if verbose:
            print(f"  Loaded existing RAG store ({len(pipeline._chunks)} chunks).")
        return pipeline

    # First time: full ingest from live sources
    pipeline.ingest_all(verbose=verbose)
    return pipeline


# ── CLI ───────────────────────────────────────────────────────────────

def cli():
    """Command-line interface for RAG pipeline operations."""
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python rag_pipeline.py ingest              # Full ingest (crawl live sources)")
        print("  python rag_pipeline.py query \"<query>\"      # Query the store")
        print("  python rag_pipeline.py refresh              # Incremental crawl + upsert")
        print("  python rag_pipeline.py stats                # Show store statistics")
        print("  python rag_pipeline.py demo                 # Run a full demo")
        return

    command = sys.argv[1]

    if command == "ingest":
        pipeline = RAGPipeline()
        pipeline.ingest_all()

    elif command == "query":
        if len(sys.argv) < 3:
            print("Usage: python rag_pipeline.py query \"<query>\" [--date YYYY-MM-DD]")
            return

        query_text = sys.argv[2]
        check_date = None
        if "--date" in sys.argv:
            idx = sys.argv.index("--date")
            if idx + 1 < len(sys.argv):
                check_date = date.fromisoformat(sys.argv[idx + 1])

        pipeline = build_rag_pipeline(verbose=False)

        print(f"\nQuery: {query_text}")
        if check_date:
            print(f"Date: {check_date}")
        print("=" * 60)

        results = pipeline.query(query_text, check_date=check_date, top_k=8)
        for i, (chunk, score) in enumerate(results, 1):
            active = "ACTIVE" if chunk.is_active(check_date or date.today()) else "EXPIRED"
            print(f"\n  {i}. [{active}] score={score:.3f} [{chunk.source}] {chunk.chunk_id}")
            print(f"     {chunk.content[:150]}...")
            valid_str = f"     Valid: {chunk.valid_from}"
            if chunk.valid_to:
                valid_str += f" to {chunk.valid_to}"
            else:
                valid_str += " (ongoing)"
            print(valid_str)

        # Verify expired offers are filtered
        expired_found = any(not c.is_active(check_date or date.today()) for c, _ in results)
        if not expired_found:
            print(f"\n  Temporal filter OK: all {len(results)} results are active.")
        print()

    elif command == "refresh":
        pipeline = build_rag_pipeline(verbose=False)
        pipeline.refresh()

    elif command == "stats":
        pipeline = build_rag_pipeline(verbose=False)
        pipeline.print_stats()

    elif command == "demo":
        _run_demo()

    else:
        print(f"Unknown command: {command}")
        print("Valid commands: ingest, query, refresh, stats, demo")


def _run_demo():
    """Full RAG pipeline demo."""
    print("\n" + "=" * 60)
    print("  RAG Pipeline — Full Demo")
    print("=" * 60)

    # Step 1: Build
    pipeline = RAGPipeline()
    pipeline.ingest_all()

    # Step 2: Run queries
    queries = [
        "best travel credit card with high signup bonus",
        "Chase Sapphire Preferred bonus",
        "best card for dining and groceries",
        "no annual fee cashback card",
        "premium lounge access credit card",
    ]

    ref_date = date.today()

    for query_text in queries:
        print(f"\n{'=' * 60}")
        print(f"Query: {query_text}  (date: {ref_date})")
        print(f"{'=' * 60}")

        results = pipeline.query(query_text, check_date=ref_date, top_k=5)
        for i, (chunk, score) in enumerate(results, 1):
            print(f"\n  {i}. score={score:.3f} [{chunk.source}] {chunk.chunk_id}")
            print(f"     {chunk.content[:120]}...")

        # Verify no expired offers leak through
        expired_found = any(not c.is_active(ref_date) for c, _ in results)
        if not expired_found:
            print(f"\n  Temporal filter OK: expired offers excluded")
        else:
            print(f"\n  BUG: expired offer leaked through")

    # Step 3: Show formatted context (what the LLM sees)
    print(f"\n{'=' * 60}")
    print("LLM Context Injection (what the Planner Agent sees):")
    print(f"{'=' * 60}")
    context = pipeline.get_context_string(
        "What is the best credit card to apply for right now?",
        check_date=ref_date,
        top_k=5,
    )
    print(context)

    # Step 4: Stats
    pipeline.print_stats(check_date=ref_date)


if __name__ == "__main__":
    cli()
