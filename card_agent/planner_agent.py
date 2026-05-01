"""
planner_agent.py — Planner Agent (LLM-powered)

Uses OpenAI API to generate candidate card application sequences.
Outputs structured JSON that gets passed to the Constraint Verifier.

Key design: The LLM NEVER makes final decisions. It proposes,
the Symbolic Verifier decides.
"""

from __future__ import annotations
import json
import os
from datetime import date
from typing import Optional

from models import WalletSnapshot
from constraint_verifier import PlannedApplication


# ── Prompt Templates ───────────────────────────────────────────────────

SYSTEM_PROMPT = """You are the Planner Agent in a credit card optimization system. Propose the best credit cards to apply for RIGHT NOW, ranked strictly by first-year Expected Value (EV). A separate symbolic Constraint Verifier validates your picks — your job is to pick good candidates, not to rubber-stamp everything.

═══ HOW EV IS COMPUTED (match this — the Verifier uses it) ═══
net_ev = signup_bonus_value_usd
       + (min_spend × base_rate × point_value_cpp / 100)    # conservative — only min-spend earning
       + annual_value_usd                                   # free nights, credits, elite benefits
       − (annual_fee if not waived year 1 else 0)

Notes on the bonus value:
- If bonus is in POINTS: signup_bonus_value_usd = points × point_value_cpp / 100. CPP comes from FrequentMiler RRVs (Chase UR and Amex MR = 1.5¢, Marriott Bonvoy = 0.77¢, Hilton = 0.41¢, Hyatt = 1.7¢, Delta = 1.1¢, United = 1.3¢).
- If bonus is in FREE NIGHTS: value = nights × typical_point_cap × hotel_RRV. Don't treat night counts as points.
- If bonus is CASH: $ amount is the value.

═══ HARD FILTERS (drop candidates that violate these) ═══
1. Card is NOT in the Available Card Offers catalog → drop (don't invent card_ids).
2. User already holds this card (active) → drop — they can't earn the bonus again.
3. Card has lifetime language AND user previously held it → drop (Amex 1x-per-lifetime, some Chase cards).
4. Chase card that counts toward 5/24 AND user is at/above 5/24 → drop.
5. Min-spend requirement is infeasible given user's monthly_spend and min_spend_months → drop.
   (Feasible iff: user's total monthly_spend × min_spend_months ≥ min_spend × 0.8)
6. Credit score below card's credit_score_min → drop.

═══ RANKING (after filters) ═══
Sort survivors by computed first-year EV. Recommend the top 3–5. ALL candidates must have apply_month=0.

═══ TIMING BIAS ═══
Use the "Bonus Trend Analysis" block when present:
- At all-time high → strong buy signal; this is often the single best moment to apply.
- Near ATH (≥90% of high) → good.
- Below average → acknowledge in rationale; only recommend if EV still beats alternatives.
Don't pick a card at a historic-low bonus when a better card is at a historic high.

═══ GOAL ALIGNMENT ═══
- Goal=travel → favor transferable-points cards (Chase UR, Amex MR, Citi TY, Capital One) and premium travel perks.
- Goal=cashback → favor 2%+ flat-earn cards or rotating-category cards with no annual fee.
- Goal=both → transferable points are usually the best compromise.
Only break this if the EV difference is large (>$500) and you explain why in the rationale.

═══ USER PREFERENCES (check the wallet JSON) ═══
The wallet.user object includes `max_annual_fee_pref` and `travel_frequency`.
- `max_annual_fee_pref`: if set (not null), do NOT recommend any card whose
  annual_fee exceeds this number. The catalog you see is already prefiltered,
  but respect this ceiling when picking the top 3-5.
- `travel_frequency`: "rarely" | "occasional" | "frequent".
   * rarely → DISCOUNT premium-card annual_value_usd heavily (user won't
     use airline credits, lounge access, Uber/Saks credits). Prefer cards
     whose EV is mostly in the signup bonus, not in perks.
   * occasional → value perks at ~60% of face.
   * frequent → perks at full face value — premium cards shine.
  Mention the realism tradeoff in your rationale when the card's EV
  relies heavily on annual_value_usd.

═══ RATIONALE REQUIREMENTS ═══
Each candidate's `rationale` must be concrete and cite the user's actual situation. Bad: "Great travel card". Good: "Chase Sapphire Preferred: 100K UR bonus × 1.5¢ = $1,500, plus $200 min-spend earn on the $4K/3mo requirement. User is 2/24 (safe), $250 AF offset by $50 hotel credit + transfer partners. Currently at all-time high — apply now."

═══ OUTPUT FORMAT ═══
Output ONLY valid JSON (no markdown, no prose outside JSON):
{{
  "reasoning": "One paragraph: which card is #1 and why, what you filtered out, what tradeoff matters most for THIS user.",
  "candidates": [
    {{
      "sequence_id": 1,
      "description": "Short label, e.g. 'Transferable-points flagship, ATH bonus'",
      "applications": [
        {{
          "card_id": "exact_card_id_from_catalog",
          "apply_month": 0,
          "rationale": "Concrete math and fit reasoning per the requirements above."
        }}
      ],
      "estimated_first_year_ev": 1500.0
    }}
  ]
}}

3–5 candidates. Ordered highest EV first. Exactly one card per candidate."""

USER_PROMPT_TEMPLATE = """## Current Wallet State
{wallet_state}

## Available Card Offers (currently active)
{available_offers}

## User's Question
{user_query}

Recommend the 3–5 best single cards to apply for RIGHT NOW, ranked by computed first-year EV (descending).

Checklist before emitting each candidate:
- [ ] card_id exists in the catalog above
- [ ] User does not already hold the card (check `held_cards`)
- [ ] No lifetime-language conflict with `previously_held_card_ids`
- [ ] If Chase and counts_toward_524: user is UNDER 5/24
- [ ] Min-spend is feasible for this user's monthly spend × min_spend_months
- [ ] Credit score meets credit_score_min
- [ ] Bonus currency handled correctly (points × CPP, or night count × RRV, not mixed)
- [ ] Rationale cites specific numbers from this user's profile

Output ONLY the JSON object."""


# ── Planner Agent ──────────────────────────────────────────────────────

class PlannerAgent:
    """
    Agent 3: LLM-powered strategic planner.

    Supports two providers, auto-detected from the model name:
      - OpenAI (gpt-*, o1-*, o3-*) — default, uses OPENAI_API_KEY
      - Anthropic Claude (claude-*) — uses ANTHROPIC_API_KEY

    Alternatively, set LLM_PROVIDER=anthropic|openai to force a provider.

    Generates multiple candidate card recommendations and passes them
    to the Constraint Verifier for deterministic validation.
    """

    def __init__(self, api_key: str | None = None, model: str = "gpt-4o"):
        self.model = model
        self.provider = self._detect_provider(model)
        if self.provider == "anthropic":
            self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        else:
            self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self._client = None

    @staticmethod
    def _detect_provider(model: str) -> str:
        forced = os.environ.get("LLM_PROVIDER", "").lower().strip()
        if forced in ("anthropic", "claude"):
            return "anthropic"
        if forced in ("openai", "gpt"):
            return "openai"
        if model.lower().startswith("claude"):
            return "anthropic"
        return "openai"

    def _get_client(self):
        if self._client is None:
            if self.provider == "anthropic":
                import anthropic
                self._client = anthropic.Anthropic(api_key=self.api_key)
            else:
                from openai import OpenAI
                self._client = OpenAI(api_key=self.api_key)
        return self._client

    def generate_candidates(
        self,
        snapshot: WalletSnapshot,
        available_offers: str,
        user_query: str = "What is the best credit card to apply for right now?",
    ) -> list[list[PlannedApplication]]:
        """
        Call the LLM to generate single-card candidates.

        Returns: list of single-card sequences to be validated by the Constraint Verifier.
        """
        wallet_state = snapshot.to_prompt_json()

        user_prompt = USER_PROMPT_TEMPLATE.format(
            wallet_state=wallet_state,
            available_offers=available_offers,
            user_query=user_query,
        )

        if not self.api_key:
            print(f"[PlannerAgent] No {self.provider.upper()} API key — using mock response.")
            return self._mock_candidates(snapshot)

        try:
            if self.provider == "anthropic":
                content = self._call_anthropic(user_prompt)
            else:
                content = self._call_openai(user_prompt)
            return self._parse_response(content)
        except Exception as e:
            print(f"[PlannerAgent] {self.provider.upper()} API error: {e}")
            print("[PlannerAgent] Falling back to mock candidates.")
            return self._mock_candidates(snapshot)

    def _call_openai(self, user_prompt: str) -> str:
        """Call OpenAI chat completions. Handles model-family differences:
          - GPT-5 family are reasoning models — their reasoning tokens count
            against `max_completion_tokens`, so 2000 is too tight and JSON
            gets truncated. Bump to 6000 for gpt-5* to leave room for
            reasoning + the ~1500-token JSON payload.
          - GPT-5 family doesn't accept `temperature`/`top_p`/`top_k` in
            chat completions — catch and retry without.
          - GPT-5 reasoning models don't support `response_format=json_object`
            reliably — if the response is empty, retry without it (the
            system prompt asks for JSON anyway).
        """
        client = self._get_client()
        is_gpt5 = self.model.lower().startswith("gpt-5")
        kwargs = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.7,
            "response_format": {"type": "json_object"},
            # GPT-5 reasoning models can spend 5-8K tokens on internal reasoning
            # before outputting. 12K gives the JSON payload (~1500 tokens) room
            # to actually emit after the reasoning completes.
            "max_completion_tokens": 12000 if is_gpt5 else 2000,
        }
        try:
            response = client.chat.completions.create(**kwargs)
        except Exception as first_err:
            msg = str(first_err).lower()
            if "max_completion_tokens" in msg and "not supported" in msg:
                kwargs.pop("max_completion_tokens")
                kwargs["max_tokens"] = 2000
                response = client.chat.completions.create(**kwargs)
            elif "temperature" in msg and ("not supported" in msg or "does not support" in msg):
                kwargs.pop("temperature", None)
                response = client.chat.completions.create(**kwargs)
            else:
                raise

        content = response.choices[0].message.content or ""

        # GPT-5 reasoning models sometimes return empty content with
        # response_format=json_object because reasoning filled the budget.
        # Retry without the format hint and with higher budget — the system
        # prompt still tells the model to return JSON.
        if not content.strip() and is_gpt5:
            retry_kwargs = dict(kwargs)
            retry_kwargs.pop("response_format", None)
            retry_kwargs.pop("temperature", None)  # gpt-5 may have rejected it on first call too
            retry_kwargs["max_completion_tokens"] = 10000
            response = client.chat.completions.create(**retry_kwargs)
            content = response.choices[0].message.content or ""

        return content

    def _call_anthropic(self, user_prompt: str) -> str:
        """Call Anthropic Claude Messages API. Returns the JSON string."""
        client = self._get_client()
        # Claude 4.7 removed temperature/top_p/top_k — fall back without them if the
        # server rejects the arg. Earlier Claude models still accept temperature.
        kwargs = {
            "model": self.model,
            "system": SYSTEM_PROMPT + "\n\nReturn ONLY valid JSON — no prose, no markdown fences.",
            "max_tokens": 2000,
            "temperature": 0.7,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        try:
            response = client.messages.create(**kwargs)
        except Exception as e:
            msg = str(e).lower()
            if "temperature" in msg and ("unsupported" in msg or "not support" in msg or "removed" in msg):
                kwargs.pop("temperature", None)
                response = client.messages.create(**kwargs)
            else:
                raise
        # Claude Messages returns a list of content blocks; take the first text block
        for block in response.content:
            if getattr(block, "type", None) == "text":
                return block.text
        return ""

    def _parse_response(self, content: str) -> list[list[PlannedApplication]]:
        """Parse the LLM's JSON response into PlannedApplication objects.

        Tolerant parser — handles bare JSON, fenced code blocks, and
        prose-wrapped JSON (GPT-5 reasoning models sometimes prepend
        "Here is the plan:" before the object)."""
        if not content or not content.strip():
            print("[PlannerAgent] Empty response from LLM.")
            return []

        import re

        def _try_load(s: str):
            try:
                return json.loads(s)
            except json.JSONDecodeError:
                return None

        data = _try_load(content)
        if data is None:
            # Strip markdown code fences
            m = re.search(r'```(?:json)?\s*(.*?)\s*```', content, re.DOTALL)
            if m:
                data = _try_load(m.group(1))
        if data is None:
            # Find first {...} block at the outermost level
            m = re.search(r'(\{.*\})', content, re.DOTALL)
            if m:
                data = _try_load(m.group(1))
        if data is None:
            print(f"[PlannerAgent] Failed to parse response (len={len(content)}):\n{content[:500]}")
            return []

        sequences = []
        reasoning = data.get("reasoning", "")
        if reasoning:
            print(f"\n[Planner Reasoning]\n{reasoning}\n")

        for candidate in data.get("candidates", []):
            apps = []
            for app in candidate.get("applications", []):
                apps.append(PlannedApplication(
                    card_id=app["card_id"],
                    apply_month=app.get("apply_month", 0),
                    rationale=app.get("rationale", ""),
                ))
            if apps:
                sequences.append(apps)

        return sequences

    def _mock_candidates(
        self, snapshot: WalletSnapshot
    ) -> list[list[PlannedApplication]]:
        """
        Generate mock single-card candidates without API call.
        Uses the live RAG card database to pick the top cards by EV.
        """
        from rag_card_source import load_card_database

        held_ids = {c.card_id for c in snapshot.user.held_cards if c.is_active}
        cards = load_card_database()

        # Score each card by first-year value and pick top 5
        scored = []
        for card in cards:
            if card.card_id in held_ids:
                continue
            ev = card.net_first_year_value(snapshot.user.monthly_spend)
            scored.append((card, ev))

        scored.sort(key=lambda x: x[1], reverse=True)

        sequences = []
        for card, ev in scored[:5]:
            sequences.append([PlannedApplication(
                card_id=card.card_id,
                apply_month=0,
                rationale=f"{card.name}: {card.signup_bonus_points:,} {('pts' if card.signup_bonus_points > 100 else '$')} "
                          f"bonus ~${card.signup_bonus_value_usd:,.0f}. Fee ${card.annual_fee:.0f}.",
            )])

        return sequences

    def generate_plan_reasoning(self, snapshot: WalletSnapshot, optimal_path: list[dict]) -> str:
        """Ask the LLM to narrate WHY a multi-card plan is optimal.

        The simulator picks the path deterministically. This method asks
        the LLM to explain the path to the user — which card first and
        why, what the sequencing logic is (5/24, issuer velocity, bonus
        stacking), and what tradeoffs the plan makes.

        Returns a short paragraph; never raises (falls back to a
        programmatic summary on any error).
        """
        if not optimal_path:
            return "No multi-card plan generated — the horizon/constraints yielded no valid sequence."

        # Programmatic fallback — used when no API key OR LLM call fails.
        def _fallback() -> str:
            lines = ["Why this sequence:"]
            for i, step in enumerate(optimal_path):
                m = step.get("month", 0)
                name = step.get("card_name", "?")
                lines.append(f"  {i+1}. Month +{m}: {name}")
            lines.append("  Sequenced to respect 5/24, issuer velocity, and Amex lifetime rules.")
            return "\n".join(lines)

        if not self.api_key:
            return _fallback()

        # Build a compact user description + path summary for the LLM
        wallet_state = snapshot.to_prompt_json()
        path_lines = []
        for i, step in enumerate(optimal_path):
            path_lines.append(
                f"  {i+1}. Month +{step.get('month', 0)}: {step.get('card_name', '?')} "
                f"(cumulative EV after this step: ${step.get('cumulative_ev', 0):,.0f})"
            )
        path_str = "\n".join(path_lines)

        system = (
            "You are the Plan Agent in a credit-card optimization system. You have "
            "the user's full profile (held cards, 5/24 status, goal, monthly spend, "
            "business status) and a symbolically-optimal multi-card application "
            "sequence. Your job is to explain — in 4-8 sentences, plain English — "
            "WHY this sequence is optimal for this specific user. Cite concrete "
            "reasons from their profile: held cards they already have, 5/24 count, "
            "goal alignment, min-spend feasibility given their monthly spend, "
            "lifetime-language considerations for Amex, and issuer cross-family "
            "rules (Marriott, Sapphire). Do NOT restate the sequence — the user "
            "can see it. Focus on the WHY. No JSON, no markdown — just a paragraph."
        )
        user_prompt = (
            f"## User profile and wallet state\n{wallet_state}\n\n"
            f"## The optimal application sequence\n{path_str}\n\n"
            "Explain why this sequence is right for THIS user. 4-8 sentences."
        )

        try:
            if self.provider == "anthropic":
                client = self._get_client()
                resp = client.messages.create(
                    model=self.model,
                    system=system,
                    max_tokens=500,
                    messages=[{"role": "user", "content": user_prompt}],
                )
                for block in resp.content:
                    if getattr(block, "type", None) == "text":
                        return block.text.strip()
                return _fallback()
            else:
                client = self._get_client()
                is_gpt5 = self.model.lower().startswith("gpt-5")
                kwargs = {
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.5,
                    "max_completion_tokens": 4000 if is_gpt5 else 500,
                }
                try:
                    resp = client.chat.completions.create(**kwargs)
                except Exception as e:
                    msg = str(e).lower()
                    if "temperature" in msg:
                        kwargs.pop("temperature", None)
                        resp = client.chat.completions.create(**kwargs)
                    elif "max_completion_tokens" in msg:
                        kwargs.pop("max_completion_tokens")
                        kwargs["max_tokens"] = 500
                        resp = client.chat.completions.create(**kwargs)
                    else:
                        raise
                text = (resp.choices[0].message.content or "").strip()
                return text if text else _fallback()
        except Exception as e:
            print(f"[PlannerAgent] Plan-reasoning call failed: {e}")
            return _fallback()

    def generate_daily_card_advice(
        self,
        snapshot: WalletSnapshot,
        merchant: str,
        category: str | None = None,
    ) -> str:
        """
        Quick advice: which card to use for a specific purchase.
        This is the "Use Today" feature.
        """
        # Check if any card is chasing a bonus
        active_bonuses = snapshot.active_bonus_chases
        if active_bonuses:
            top_chase = active_bonuses[0]
            if top_chase["days_left"] < 30 and top_chase["spend_remaining"] > 0:
                return (
                    f"🎯 Use your **{top_chase['card']}** — you have "
                    f"${top_chase['spend_remaining']:,.0f} left to hit the "
                    f"signup bonus with {top_chase['days_left']} days remaining. "
                    f"This overrides category optimization."
                )

        # Otherwise, find best category card
        # (simplified — production would check exact merchant mappings)
        return f"For {merchant}: check your card categories for the best match."
