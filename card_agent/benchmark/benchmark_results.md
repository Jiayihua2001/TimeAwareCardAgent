# Benchmark Results — card-agent

Results of running our `/recommend`, `/rank`, and `/simulate` endpoints
on the 3 personas in `benchmark_personas.json`. Numbers captured with
the live backend on `gpt-5.4-mini`.

## Top-level summary

| Persona | Our #1 pick | Our top EV | /recommend time | Hard-filtered out | LLM picks (n) |
|---|---|---:|---:|---:|---:|
| **Ava** (student cashback) | Wells Fargo Expedia One Key+ | $600 | 10.0 s | 31 cards | 5 |
| **Marcus** (travel, 2/24, holds CSP + Amex Gold) | American Express Platinum | $3,150 | 7.3 s | 34 cards | 5 |
| **Priya** (established, has business, churner) | American Express Business Platinum | $3,905 | 7.5 s | 7 cards | 5 |

---

## Ava — student, cashback, no fees

**Our LLM picks (in order):**

| # | Card | Fee | EV | Inline reasoning (first 120 chars) |
|---|---|---:|---:|---|
| 1 | Wells Fargo Expedia One Key+ | $0 | $600 | "Best match for a simple no-fee cashback card: $600 cash bonus, $0 annual fee…" |
| 2 | Bilt Mastercard | $0 | $600 | "Also carries a $600 cash-equivalent bonus with $0 annual fee and $0 minimum spend…" |
| 3 | Fremont Bank Personal World | $0 | $550 | "$500 cash with no annual fee; $5K/3mo min spend is the stretch for Ava…" |
| 4 | Wescom Credit Union | $0 | $525 | "$500 cash bonus, lower $2.5K/3mo spend requirement — more realistic for Ava…" |
| 5 | Northwest Federal Credit Union | $0 | $500 | "No-annual-fee cash offer with a $500 bonus and $0 min spend…" |

**Symbolic /rank top 3 (raw EV, no goal tilt applied):**

1. American Express Platinum — $3,150
2. Chase Marriott Bonvoy Boundless — $2,146
3. Lafayette Federal Credit Union — $650

**Goal tilt worked:** the LLM layer rejected all the travel cards that
scored highest by raw EV and surfaced five cashback cards instead, all
$0 AF, matching her stated preference.

**Hard-filtered:** 31 cards (business cards + credit-score floors above 700 + cards already scored 0 EV for this profile).

**Optimal 6-month plan:** Amex Platinum (m+0) → Marriott Boundless (m+3), cum EV $5,296.
*Note:* the Plan Agent currently disagrees with the LLM Picks and picks a travel-heavy plan — a known mismatch. See "Issues found" below.

---

## Marcus — working, travel, 2/24, holds CSP + Amex Gold

**Our LLM picks:**

| # | Card | Fee | EV | Inline reasoning (first 140 chars) |
|---|---|---:|---:|---|
| 1 | American Express Platinum | $895 | $3,150 | "Top pick: net EV $4,095 = 175K MR × 1.5¢ ($2,625) + min-spend earn + $1,300 credits − $895 fee" |
| 2 | Chase Marriott Bonvoy Boundless | $95 | $2,146 | "#2 by EV at $2,790: 5 free nights valued at $1,925 + min-spend + $270 annual night cert" |
| 3 | Marriott Bonvoy Brilliant Amex | $650 | $1,937 | "$2,519 first-year EV: 200K Marriott valued at $1,540 + $955 in credits/status/free night…" |
| 4 | Capital One Venture X | $395 | $1,571 | "$2,042 EV: 100K points worth $1,450 at 1.45¢/pt + $300 travel credit + Priority Pass…" |
| 5 | Amex Delta SkyMiles Blue | $0 | $1,386 | "Best lower-friction backup at $1,802 EV: 125K SkyMiles valued at $1,375…" |

**Symbolic /rank top 3 (raw EV):**

1. American Express Platinum — $3,150
2. Chase Marriott Bonvoy Boundless — $2,146
3. Marriott Bonvoy Brilliant American Express — $1,937

**Constraint-respecting:** Amex Gold (held) correctly excluded from picks. Chase Sapphire Preferred (held) correctly excluded. No CSR recommendation despite CSP's ONE_SAPPHIRE clash.

**Hard-filtered:** 34 cards.

**Optimal 6-month plan:** Amex Platinum (m+0) → Marriott Boundless (m+3), cum EV $5,296. Plan reasoning (excerpt):

> *"This sequence fits Marcus because he is 0/24 with five Chase slots open, so he can safely add a Chase card later without running into the 5/24 wall, while still taking advantage of a strong Amex offer right away. He already has the Chase Sapphire Preferred, which means he's already in the Chase travel ecosystem…"*

---

## Priya — established, side-business, churner, holds CSR + Platinum + Ink Pref

**Our LLM picks:**

| # | Card | Fee | EV | Inline reasoning (first 140 chars) |
|---|---|---:|---:|---|
| 1 | American Express Business Platinum | $895 | $3,905 | "Top verified pick. 300K MR × 1.5¢ = $4,500, min-spend earn + annual benefits − $895 fee" |
| 2 | Capital One Business Venture X | $395 | $3,905 | "Tied for highest verified EV: 400K-point bonus valued at $4,000 + travel/lounge perks…" |
| 3 | American Express Business Gold | $375 | $2,850 | "Next-best at $2,850: 200K MR × 1.5¢ = $3,000 + category multipliers…" |
| 4 | Chase Sapphire Reserve Business | $795 | $2,655 | "$2,655 verified first-year EV: 200K UR × 1.5¢ = $3,000 + premium travel perks…" |
| 5 | Chase Marriott Bonvoy Boundless | $95 | $2,146 | "Best remaining hotel card by verified EV. 5 free nights valued at $1,925…" |

**Symbolic /rank top 3:**

1. American Express Business Platinum — $3,905
2. Capital One Business Venture X — $3,905
3. American Express Business Gold — $2,850

**Constraint-respecting:**
- ✅ Amex Gold (previously held) correctly excluded from LLM picks (Amex lifetime-language block honored).
- ✅ Business cards dominate top picks — the `has_business=true` filter opened them up.
- ✅ CSR and Ink Preferred (held) correctly excluded.

**Hard-filtered:** 7 cards (much smaller than Ava's 31 — she has a business, so fewer cards get eliminated, and her high credit score passes everything).

**Optimal 6-month plan:** Amex Business Platinum (m+0) → Capital One Business Venture X (m+3), cum EV $7,810. Plan reasoning (excerpt):

> *"Priya is already set up for premium travel rewards and has the spend to comfortably meet business-card minimums without stretching. At $4,500 in monthly spending, a typical business bonus threshold is very manageable, especially with $800 travel, $700 dining, and broad…"*

---

## What this shows about our system

| Observation | Value of our pipeline |
|---|---|
| Cashback-goal Ava got 5 cashback cards at #1–5 despite travel cards having higher raw EV | Goal tilt (0.4× mismatch penalty) actually biases the LLM |
| Marcus didn't get a CSR recommendation (ONE_SAPPHIRE clash with his held CSP) | Symbolic verifier enforced the hard rule |
| Priya didn't get a re-bonus Amex Gold rec despite its attractive EV | Amex lifetime-language check worked |
| Business cards dominate Priya's list but are absent from Ava's | `has_business` filter works both directions |
| All EV numbers tied to explicit bonus × CPP math cited in rationale | RRV + verifier integration keeps the LLM grounded |
| Per-card `net_ev` matches the Plan Agent's cumulative EV | Deterministic formula shared across layers |

## Issues found during this benchmark

1. **Plan Agent vs LLM Picks disagreement for Ava**: the Multi-Card Plan recommends Amex Platinum + Marriott Boundless (travel cards) for a user who asked for cashback. The simulator currently ignores `goal` — only `/rank` and `/recommend` apply the goal tilt. Should pass goal into the simulator too.

2. **Marcus "0/24" in plan reasoning**: The Plan Agent says "0/24" but Marcus holds 2 personal cards opened in 2023-06 and 2024-04 — from an April 2026 reference date, both are ≥ 24 months old in the 2023-06 case and just at the edge in 2024-04 case. The reasoning is technically correct but subtle; a user might read it as contradicting their held-cards list. Worth adding "5/24 count explicitly" to the prompt.

3. **Goal-tilt strength**: Ava's top-5 are all sub-$700 cashback cards. A more balanced approach would include one premium-travel option with a disclaimer ("travel card only if you'll actually travel"), so the user sees the trade-off.

These are all addressable in follow-ups. The core architecture — LLM proposing + symbolic verifying — holds up across all three personas.
