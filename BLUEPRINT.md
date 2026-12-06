# AegisPM Blueprint — Problem 5: Autonomous Portfolio Management System

## 1. Objective
Architect a deterministic **Multi-Agent Autonomous Portfolio Management System** managing **50 distinct client accounts** continuously over a **2-year horizon (504 trading days = 25,200 account-days)** with **zero compliance breaches or unsuitable trades** and **ACID double-entry ledger integrity**.

## 2. Multi-Agent Mesh Architecture
```text
[1. MarketRegimeAgent]  ──(504-day prices, yield shifts, regimes)──▶ [2. StrategyAgent (x50 Accounts)]
                                                                               │
                                                                 Proposed Target Weights
                                                                               ▼
[4. AtomicLedgerAgent]  ◀──(Approved Orders Only)──  [3. ComplianceGuardianAgent (Hard Gate)]
  (SQLite ACID + SHA-256)                             (Rating, Duration, Cap, ESG, Cash, Tier)
```

1. **MarketRegimeAgent (`src/agents/market_agent.py`):** Simulates 504 trading days across 7 multi-asset Indian fixed-income & equity instruments (`TBILL_91D`, `GSEC_10Y`, `CORP_AAA`, `CORP_AA`, `HY_CREDIT`, `NIFTY_EQ`, `COAL_FF`) spanning three regimes: *Normal Expansion*, *RBI Rate-Hike Shock*, and *Credit Drawdown & Recovery*.
2. **StrategyAgent (`src/agents/strategy_agent.py`):** Computes rolling 20-day realized volatility and **Risk-Parity (Inverse-Volatility)** target weights tilted by each client's return target, then projects weights onto the mandate's feasible simplex.
3. **ComplianceGuardianAgent (`src/agents/compliance_agent.py`):** Hard pre-trade invariant gate enforcing 6 deterministic rules on **every proposed rebalance and manual order**:
   - Credit Rating Floor (`AAA >= AA >= A >= BBB`)
   - Risk-Tier Suitability (`asset.risk_tier <= mandate.max_risk_tier`)
   - Single-Asset Concentration Cap (`weight <= max_single_asset_pct`)
   - Minimum Liquid Cash Buffer (`TBILL/Cash >= min_cash_pct`)
   - Portfolio Modified Duration Ceiling (`sum(w_i * dur_i) <= max_duration_years`)
   - ESG / Sector Exclusions (`asset.sector not in excluded_sectors`) + Zero Shorting / Zero Negative Cash
4. **AtomicLedgerAgent (`src/agents/ledger_agent.py`):** Persists every account, daily NAV snapshot, and approved double-entry trade posting (`Decimal` precision + `SUM(debit + credit) == 0`) inside SQLite ACID transactions with a tamper-evident **SHA-256 hash chain** per account.

## 3. Repository Layout (`Finance_prjt_yubi/`)
- `README.md`, `SUBMISSION.md`, `BLUEPRINT.md`, `Dockerfile`, `Makefile`, `requirements.txt`, `pyproject.toml`
- `src/`: `models.py`, `agents/` (`market_agent.py`, `strategy_agent.py`, `compliance_agent.py`, `ledger_agent.py`), `simulation/runner.py`, `api.py`, `main.py`, `static/index.html`
- `tests/`: `test_portfolio_system.py`, `test_invariants.py` (Hypothesis property proofs)
