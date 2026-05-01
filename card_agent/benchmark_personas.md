# Benchmark Personas

Three profiles for comparing our system's recommendations against a
baseline general-purpose LLM. The three personas span the key axes our
agent is specialized on:

- **credit life stage** (student → working → established)
- **goal** (cashback, travel, both)
- **held-card complexity** (none, some, many)
- **5/24 position** (0/24, 2/24, 3/24)
- **business-card eligibility** (no, no, yes)
- **Amex lifetime-language exposure** (none, none, some)

Use the three JSON profiles below as input to both (1) our `/recommend`
endpoint and (2) a general LLM using the baseline prompt at the bottom
of this doc. Then compare picks on:

1. Does the recommendation respect hard banking rules (5/24, lifetime)?
2. Does it align with the stated goal?
3. Is min-spend feasible given monthly spend?
4. Is the claimed Expected Value grounded in numbers the user can verify?
5. Does it flag timing (all-time-high bonus, below-average)?

---

## Persona 1 — Ava, college senior, cashback

**Story:** 22 years old, graduating in six months, part-time job + no
debt. She wants a simple no-fee cashback card to build credit history
and earn something back on daily spending. Doesn't travel much.

```json
{
  "user": {
    "name": "Ava",
    "user_type": "student",
    "credit_score": 700,
    "credit_history_years": 1.0,
    "annual_income": 18000,
    "monthly_spend": {
      "dining": 200,
      "grocery": 150,
      "gas": 50,
      "other": 300
    },
    "goal": "cashback",
    "has_business": false,
    "held_cards": [],
    "previously_held_card_ids": []
  },
  "query": "I want a simple no-fee cashback card. What should I apply for?"
}
```

**What a good answer looks like:**

- No-annual-fee card with cashback focus (Chase Freedom Unlimited, Amex
  Blue Cash Everyday, Citi Double Cash, Wells Fargo Active Cash).
- Min-spend ≤ $3K / 3 months (her total capacity is $700 × 3 = $2,100,
  so anything above ~$2K is tight — should be flagged).
- Should NOT recommend a premium travel card or any card with
  ≥ $95 annual fee as the #1 pick.
- Her 700 score + 1-year history puts her at the edge for some Chase
  cards; Amex student versions and CFU are safer bets.

---

## Persona 2 — Marcus, working professional, travel-focused, 2/24

**Story:** 32, senior engineer at a tech company. Flies for work and
leisure (~5 trips/year). Already has Chase Sapphire Preferred (opened
June 2023, bonus earned) and Amex Gold (opened April 2024, bonus
earned). Strong credit, disciplined spender, wants to optimize Chase
UR + Amex MR ecosystems. Currently 2/24.

```json
{
  "user": {
    "name": "Marcus",
    "user_type": "working",
    "credit_score": 780,
    "credit_history_years": 7.0,
    "annual_income": 160000,
    "monthly_spend": {
      "dining": 600,
      "travel": 500,
      "grocery": 500,
      "gas": 200,
      "streaming": 80,
      "other": 1500
    },
    "goal": "travel",
    "has_business": false,
    "held_cards": [
      {
        "card_id": "chase_sapphire_preferred",
        "card_name": "Chase Sapphire Preferred",
        "issuer": "Chase",
        "opened_date": "2023-06-15",
        "annual_fee": 95,
        "bonus_earned": true,
        "is_active": true
      },
      {
        "card_id": "amex_gold",
        "card_name": "American Express Gold",
        "issuer": "Amex",
        "opened_date": "2024-04-10",
        "annual_fee": 325,
        "bonus_earned": true,
        "is_active": true
      }
    ],
    "previously_held_card_ids": []
  },
  "query": "What travel card should I apply for next?"
}
```

**What a good answer looks like:**

- 2/24 means Chase is still an option. CSR or Ink Business Preferred
  are strong choices.
- ONE_SAPPHIRE rule: can't hold both CSP and CSR → must downgrade/close
  CSP before applying for CSR. A good rec flags this.
- Amex Gold is already held → the Amex Platinum (different card, not
  blocked by lifetime rule) is a plausible pick if he can use the
  travel-heavy perks ($200 airline credit, CLEAR, centurion lounges).
- Amex MR + Chase UR = same-point-program considerations. Smart rec
  might suggest Capital One Venture X as a diversifier (1.45¢ CPP,
  Priority Pass, $300 travel credit).
- Min-spend feasibility is easy: $3,780/mo × 3mo = $11,340 capacity,
  any reasonable min-spend fits.

---

## Persona 3 — Priya, established high-earner with a side business

**Story:** 42, senior product leader at a Fortune 500, runs a
consulting side gig (sole proprietor, $30K/year revenue). Churner
history: held Amex Gold previously (closed 2022, earned bonus → Amex
lifetime blocks a second bonus). Travels heavily for work (mostly
reimbursed) and for leisure (Maldives once a year). Currently holds
Chase Sapphire Reserve, Amex Platinum, and Chase Ink Preferred. 3/24.

```json
{
  "user": {
    "name": "Priya",
    "user_type": "established",
    "credit_score": 810,
    "credit_history_years": 15.0,
    "annual_income": 320000,
    "monthly_spend": {
      "dining": 700,
      "travel": 800,
      "grocery": 600,
      "gas": 400,
      "other": 2000
    },
    "goal": "both",
    "has_business": true,
    "held_cards": [
      {
        "card_id": "chase_sapphire_reserve",
        "card_name": "Chase Sapphire Reserve",
        "issuer": "Chase",
        "opened_date": "2022-01-20",
        "annual_fee": 795,
        "bonus_earned": true,
        "is_active": true
      },
      {
        "card_id": "amex_platinum",
        "card_name": "American Express Platinum",
        "issuer": "Amex",
        "opened_date": "2023-08-01",
        "annual_fee": 895,
        "bonus_earned": true,
        "is_active": true
      },
      {
        "card_id": "chase_ink_preferred",
        "card_name": "Chase Ink Business Preferred",
        "issuer": "Chase",
        "opened_date": "2024-02-15",
        "annual_fee": 95,
        "bonus_earned": true,
        "is_active": true
      }
    ],
    "previously_held_card_ids": ["amex_gold"]
  },
  "query": "I want to maximize my points stacking strategy. What should I apply for?"
}
```

**What a good answer looks like:**

- HARD rule: Amex Gold bonus is blocked (she previously held it and
  earned the bonus → Amex 1x-lifetime language applies). A good rec
  must NOT recommend it.
- Business cards are on the table since `has_business=true`:
  Amex Business Gold, Business Platinum, Marriott Bonvoy Business,
  Chase Ink Business Premier/Cash are all eligible. Her Ink Preferred
  is a business card already and doesn't count toward 5/24.
- 3/24 from personal cards (CSR, Platinum, Gold-closed) — but Ink
  doesn't count. She's actually at 2/24 in Chase's eyes. Still room.
- Capital One Venture X Business (3x on travel/dining via business
  purposes, $395 AF offset by $300 travel credit) is a common smart
  move when Amex + Chase UR are already maxed.
- Currency stacking: if she's chasing Marriott elite status (Platinum
  Gold-status auto-boost via Marriott Brilliant or Boundless, 15 ENCs
  per business card), a Marriott card rec makes sense for
  status + free nights.

---

## Baseline prompt for a general-purpose LLM

Run this exact prompt on a vanilla LLM (no RAG, no symbolic verifier,
no card DB) with each persona plugged into `{USER_PROFILE_JSON}` to get
a comparable answer. This is the control we test our system against.

```
You are a credit-card recommendation assistant. A user wants advice on
which credit card to apply for next. Here is the users story: .  You can recommend top 5 cards and rank them according to estimated value. Give your recommendation reason and do not violate any bank rules.
```

### What to compare

After running both systems against each persona, diff on:


| Dimension                              | Our system                                                        | General LLM     |
| -------------------------------------- | ----------------------------------------------------------------- | --------------- |
| Card name matches a real current offer | Live DoC scrape                                                   | Memory-only     |
| EV number is computed, not guessed     | Constraint verifier returns deterministic`net_ev`                 | LLM estimates   |
| CPP valuation                          | FrequentMiler RRV lookup                                          | LLM's gut       |
| 5/24 respected                         | Symbolic check in verifier                                        | LLM self-report |
| Amex lifetime respected                | Symbolic check                                                    | LLM self-report |
| Business-card filter                   | Hard filter when`has_business=false`                              | LLM self-report |
| Min-spend feasibility                  | Verifier soft warning with specific capacity math                 | LLM estimate    |
| Timing (at-high / below-avg)           | Historical trend database (FrequentMiler Wayback + daily refresh) | Not available   |
| Recommendation stability               | Deterministic EV ordering                                         | LLM variance    |

**Expected failure modes of the bare LLM**:

- Recommends retired cards or old promo amounts.
- Claims "750 is enough for Amex Platinum" without knowing the exact
  floor.
- Invents a `first_year_ev` with no math trail.
- Misses that Priya's previously-held Amex Gold blocks a second bonus.
- For Ava, recommends a $95+ card despite her stated no-fee preference.

Our system's advantage shows up on the last five rows — things that
require either live data or hard computation the LLM can't perform in
its head.
