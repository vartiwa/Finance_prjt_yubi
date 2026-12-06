# AegisPM — Autonomous Multi-Agent Portfolio Management System

> **Yubi Engineering Campus Challenge | Problem 5: Autonomous Portfolio Management System**  
> **Author:** Varun Tiwari (`VIT Bhopal | 23BAI10939`) · **Submission Details:** [SUBMISSION.md](./SUBMISSION.md)

Continuous, compliant algorithmic wealth management across **50 segregated client accounts** over a **2-year horizon (504 trading days = 25,200 account-days)** with deterministic pre-trade mandate enforcement and an ACID double-entry SHA-256 ledger.

---

## Project Idea & How It Works (In Simple Words)

Imagine a wealth manager running **50 different client portfolios** every single day — a retired couple needing safe government bonds, an ESG fund that bans coal debt, a corporate treasury keeping high cash reserves, and a growth client seeking higher returns.

When automated trading runs across 50 accounts for **2 years (504 trading days)**, two things typically break:
1. During market swings or interest rate hikes, an optimizer may buy an **unsuitable risky asset** (for example, putting a retiree into `BBB` junk credit) or drop cash below safe levels.
2. Floating-point rounding or unlogged edits can leave account balances inaccurate or unauditable.

**AegisPM solves this by separating decision-making from rule enforcement using 4 cooperating agents:**

1. **The Economy (`MarketRegimeAgent`)** — Simulates 504 trading days across 7 Indian fixed-income and equity instruments through 3 realistic phases: steady **Expansion**, a sudden **Rate-Hike Shock**, and **Recovery**.
2. **The Portfolio Manager (`StrategyAgent` × 50)** — Checks each asset's recent 20-day volatility and shifts more weight toward calmer assets (*Inverse-Volatility Risk Parity*), then proposes Buy/Sell trades tailored to each client's goal.
3. **The Compliance Gatekeeper (`ComplianceGuardianAgent`)** — Acts as a strict wall between strategy and money. Before any trade is executed, it checks **7 hard rules** (credit rating floor, risk tier, banned sectors like fossil fuels, cash reserve minimum, single-asset limit, duration cap, and no borrowing). If even one rule fails, the trade is **blocked immediately**.
4. **The Tamper-Proof Ledger (`AtomicLedgerAgent`)** — Records approved trades in an ACID SQLite ledger using exact `Decimal` money math (`debits + credits = 0.00`) and links every transaction with a **SHA-256 hash chain** so any hidden alteration to past trades is instantly detected.

**What You See in the Live Dashboard (`http://127.0.0.1:8000`):**
- **Portfolio Overview:** Track total assets growing from **₹88.60 Cr → ₹100.54 Cr** across **25,200 daily rule checks** with **0 breaches**.
- **50 Client Accounts Drawer:** Search or filter any client (`ACC-101` to `ACC-150`) to inspect their rules, current asset mix, growth chart, and verified trade history.
- **Rogue Trade & Stress Lab:** Click **Test Junk Buy** to deliberately send a rule-breaking order (such as buying high-yield `HY_CREDIT` for a conservative retiree) and watch the compliance gate intercept and explain every violated rule live.

---

## One-Command Execution (< 15 Seconds)

```bash
# Run full automated test + Hypothesis invariant suite, compliance demo, and 50x504 simulation
pip install -r requirements.txt && pytest -v && python -m src.main --mode all
```

Or via `make` / Docker:

```bash
make run
# or containerized end-to-end verification:
docker build -t aegis-pm . && docker run --rm aegis-pm
```

To launch the live interactive web workbench & API at **http://127.0.0.1:8000**:

```bash
python -m src.main --mode server --port 8000
```

---

## Key Empirical Results

| Evaluation Metric | Verified Result |
| :--- | :--- |
| Concurrent Client Mandates | **50** (`ACC-101`–`ACC-150`, 5 archetypes) |
| Continuous Trading Horizon | **504 trading days** (2 years, 3 macro regimes) |
| Daily Compliance Audits Performed | **25,200** account-days |
| End-of-Day Compliance Breaches | **0** |
| Adversarial / Rogue Orders Blocked | **30 / 30** (100% intercepted pre-trade) |
| Approved & Settled Rebalance Trades | **11,560** |
| Aggregate AUM Progression (INR) | `₹886,041,218.24` → `₹1,005,382,079.79` |
| Mean Portfolio Sharpe Ratio (`rf = 5.5%`) | **0.38** |
| Full 50-Account × 504-Day Runtime | **792.21 ms** |
| ACID Double-Entry & SHA-256 Hash Chains | **50 / 50 intact** (`all_hash_chains_intact = true`) |
| Automated Pytest + Hypothesis Invariant Suite | **6 / 6 passing** |

---

## System Architecture & Execution Flow

```text
  MarketRegimeAgent (504 trading days: Expansion / Rate-Hike Shock / Recovery)
           │
           ▼
  50 x StrategyAgent (20-Day Rolling Inverse-Volatility Risk Parity + Mandate Projection)
           │  OrderProposal (BUY / SELL)
           ▼
  ComplianceGuardianAgent (7 Deterministic Pre-Trade Suitability & Risk Invariants)
      ├──► BLOCKED  ──► compliance_audit_log (SQLite audit trail; cash/NAV untouched)
      └──► APPROVED
           ▼
  AtomicLedgerAgent (SQLite ACID Transaction + Decimal q2 Double-Entry + SHA-256 Chain)
```

### Multi-Agent Responsibilities
1. **`MarketRegimeAgent`** ([src/agents/market_agent.py](./src/agents/market_agent.py)): Generates daily returns across 7 Indian fixed-income, credit, and equity instruments (`TBILL_91D`, `GSEC_10Y`, `CORP_AAA`, `CORP_AA`, `COAL_FF`, `HY_CREDIT`, `NIFTY_EQ`) spanning Expansion (`Days 0–169`), Rate-Hike Shock (`Days 170–269`), and Recovery (`Days 270–503`).
2. **`StrategyAgent`** ([src/agents/strategy_agent.py](./src/agents/strategy_agent.py)): Allocates across 5 client archetypes (`CONSERVATIVE_RETIREE`, `BALANCED_HNI`, `INSTITUTIONAL_TREASURY`, `ESG_SUSTAINABLE`, `GROWTH_WEALTH`) using constrained 20-day inverse-volatility risk parity (`w_i ∝ 1 / σ_i`).
3. **`ComplianceGuardianAgent`** ([src/agents/compliance_agent.py](./src/agents/compliance_agent.py)): Enforces 7 hard pre-trade invariants before settlement and runs daily EOD audits:
   - Credit Rating Floor (`BBB < A < AA < AAA`)
   - Suitability Risk-Tier Ceiling (`risk_tier <= max_risk_tier`)
   - ESG / Sector Exclusion Guard (`FOSSIL_FUEL`, `STRUCTURED_CREDIT`, `BROAD_EQUITY`)
   - Zero Leverage / Non-Negative Cash Floor
   - Minimum Liquid Cash Buffer (`min_cash_pct`)
   - Single-Asset Concentration Cap (`max_single_asset_pct`)
   - Post-Trade Portfolio Duration Ceiling (`max_duration_years`)
4. **`AtomicLedgerAgent`** ([src/agents/ledger_agent.py](./src/agents/ledger_agent.py)): Executes approved orders in SQLite ACID transactions with `decimal.Decimal` (`ROUND_HALF_UP`) precision so `cash_delta + asset_delta == 0.00`, chaining every entry via `SHA-256` (`verify_account_chain()`).

---

## Repository Structure

```text
Finance_prjt_yubi/
├── README.md                        # Architectural overview, metrics & run commands
├── SUBMISSION.md                    # Concise 8-section Yubi technical dossier
├── BLUEPRINT.md                     # Detailed multi-agent specification
├── Dockerfile                       # Pinned container build & automated run
├── Makefile                         # One-command helpers (run, test, demo, sim, server)
├── pyproject.toml                   # Project & pytest configuration
├── requirements.txt                 # Strictly pinned dependencies (==)
├── src/
│   ├── models.py                    # Pydantic v2 contracts & rating rankings
│   ├── api.py                       # FastAPI REST API + CSP & API-key middleware
│   ├── main.py                      # CLI runner (--mode sim | demo | server | all)
│   ├── agents/
│   │   ├── market_agent.py          # 7-asset, 3-regime stochastic market simulation
│   │   ├── strategy_agent.py        # 50 mandates + 20d inverse-vol risk parity
│   │   ├── compliance_agent.py      # 7-invariant pre-trade gatekeeper + EOD audit
│   │   └── ledger_agent.py          # ACID SQLite double-entry + SHA-256 chain
│   ├── simulation/
│   │   └── runner.py                # 50-account x 504-day orchestrator & stress lab
│   └── static/
│       └── index.html               # Interactive 50-account workbench UI
└── tests/
    ├── test_portfolio_system.py     # Unit, API & SQLite tamper-detection integration tests
    └── test_invariants.py           # Hypothesis property-based fuzzing across seeds
```

---

## Interactive API & Security Controls

Optional authentication via `AEGIS_API_KEY` (verified with `hmac.compare_digest` via `X-API-Key` or `Authorization: Bearer` on `/v1/*`). Responses enforce `Content-Security-Policy` (`default-src 'self'`), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy: no-referrer`.

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/` | Interactive AegisPM 50-Account & Compliance Workbench |
| `GET` | `/health` | Service health, breach count & hash-chain status |
| `GET` | `/v1/summary` | Aggregate 50-account KPIs, asset universe & regime markers |
| `POST` | `/v1/simulate` | Re-run simulation with custom `trading_days` & `seed` |
| `GET` | `/v1/accounts/{account_id}` | Account mandate, current allocations, NAV curve & SHA-256 journal |
| `PUT` | `/v1/mandates/{account_id}` | Update client mandate limits dynamically |
| `POST` | `/v1/orders/test` | Evaluate a manual `OrderProposal` against the live compliance gate |
| `GET` | `/v1/audit/blocked` | Inspect rejected/rogue orders in the SQLite audit log |
