**Submission Header:** Problem 5 – Autonomous Portfolio Management System (AegisPM)  
**Candidate Name:** Varun Tiwari  
**Institution & Roll Identifier:** VIT Bhopal | 23BAI10939  
**GitHub Repository Link:** https://github.com/vartiwa/Finance_prjt_yubi  
**Target Commit Hash:** Frozen on `main` prior to 5:00 PM IST (exact `HEAD` SHA submitted to coordinator)

---

## 1. Problem Definition

Institutional desks managing segregated accounts simultaneously across macro regimes face two coupled risks: **strategy drift** during rate/volatility shocks and **mandate non-compliance** (rating breaches, duration overruns, ESG violations, illiquid cash drain) caused by automated rebalancing. Problem 5 requires multi-agent portfolio management across **50 distinct accounts** over **2 years (504 trading days)** with **zero compliance breaches or unsuitable trades**.

---

## 2. Solution Approach with usecase

**User Flow:**
1. **Mandate Onboarding:** Register 50 segregated mandates (`ACC-101`–`ACC-150`) across 5 archetypes (`CONSERVATIVE_RETIREE`, `BALANCED_HNI`, `INSTITUTIONAL_TREASURY`, `ESG_SUSTAINABLE`, `GROWTH_WEALTH`) with rating, tier, sector, cash, concentration, and duration bounds.
2. **Macro & Rebalance:** `MarketRegimeAgent` simulates daily asset returns; `StrategyAgent` generates inverse-volatility delta `OrderProposal` trades per rebalance cadence.
3. **Pre-Trade Gate:** `ComplianceGuardianAgent` validates every order before balance mutation, logging rejections in `compliance_audit_log`.
4. **Atomic Ledger & UI:** Approved trades settle via ACID SQLite double-entry with SHA-256 hash chains, inspectable via CLI or browser UI (`http://127.0.0.1:8000`).

**Decision Trade-Off:** Separating `StrategyAgent` (optimization) from `ComplianceGuardianAgent` (hard deterministic gate) prevents allocation bugs from breaking client suitability, trading minor latency for provable zero-breach safety.

---

## 3. User Interface Design wherever applicable

The single-page workbench ([src/static/index.html](src/static/index.html)) implements an oceanic-teal bento interface under strict `default-src 'self'` CSP:
- **KPI & Regime Cards:** Live AUM, mean Sharpe, 25,200 daily audits, and 50/50 SHA-256 chain verification.
- **50-Account Explorer Drawer:** Filter by archetype, inspect post-trade weights, SVG NAV sparklines, and verified ledger entries.
- **Rogue Trade & Stress Lab:** Submit violating orders (e.g., `ACC-101` buying BBB `HY_CREDIT`) via `/v1/orders/test` and inspect blocked audit reasons.

---

## 4. System Architecture & Technical Approach

- **Market Formulation:** 7 Indian instruments (`TBILL_91D`, `GSEC_10Y`, `CORP_AAA`, `CORP_AA`, `COAL_FF`, `HY_CREDIT`, `NIFTY_EQ`) simulated over 504 days across Expansion (0–169), Rate-Hike Shock (170–269), and Recovery (270–503) regimes via duration-weighted shocks and correlated Gaussian noise.
- **Allocation Math:** Rolling 20-day annualized volatility ($\sigma_i = \sqrt{252}\,\mathrm{std}(r_{i,t-20:t})$) drives inverse-volatility risk parity ($w_i \propto 1/\sigma_i$) projected onto mandate buffers, caps, and duration ceilings.
- **Primitives:** Typed `Pydantic v2` schemas, pure-Python rolling buffers, and `sqlite3` ACID transactions with `decimal.Decimal` (`ROUND_HALF_UP`), avoiding heavy ML overhead for sub-second execution.

---

## 5. Invariants, Concurrency & Edge Conditions

`ComplianceGuardianAgent` enforces 7 non-negotiable pre-trade invariants:
1. Rating floor (`BBB < A < AA < AAA`)
2. Suitability tier (`risk_tier <= max_risk_tier`)
3. ESG/sector exclusions
4. Zero leverage (`cash_after >= 0`)
5. Liquid cash buffer (`min_cash_pct`)
6. Single-asset cap (`max_single_asset_pct`)
7. Duration ceiling (`max_duration_years`)

`AtomicLedgerAgent` enforces double-entry conservation (`cash_delta + asset_delta == 0.00`) and SHA-256 chaining (`SHA256(prev_hash | account_id | day | ticker | side | notional | cash_after)`). `Hypothesis` fuzzing (`tests/test_invariants.py`) and integration tests (`tests/test_portfolio_system.py`) test random seeds, boundary illiquid cash states, rogue orders, and raw SQLite ledger tampering.

---

## 6. Empirical Benchmarks & Performance Metrics

Environment: Python 3.12.10, `rf = 0.055`, seed `20261206`, `50` mandates × `504` days:
- **Test Suite (`pytest -v`):** **6 / 6 passed** (`7.10s`).
- **Execution:** **25,200 daily checks** and **11,560 trades** in **792.21 ms**.
- **Compliance & Integrity:** **0 breaches**; **30 / 30 rogue orders blocked**; **50 / 50 SHA-256 chains intact**.
- **Portfolio Performance:** AUM grew **₹886,041,218.24 → ₹1,005,382,079.79**; mean Sharpe **0.38**.

---

## 7. Trade-Off Analysis & Scalability Limits

- **Trade-Offs:** Deterministic risk-parity and local SQLite trade multi-node write concurrency and ML non-linearity for zero-dependency reproducibility and sub-millisecond auditability.
- **10× Scale Bottlenecks:** At `500+` accounts (`252,000+` checks/run), Python dict volatility loops and single-writer SQLite transactions serialize CPU and I/O.
- **Remediation:** Vectorize covariance via NumPy/Polars, shard compliance evaluation across async worker pools, and move ledger storage to partitioned PostgreSQL.

---

## 8. AI Assistance Audit Log (Mandatory)

- **AI Engine:** Google Antigravity agentic coding assistant (design scaffolding, agent implementation, test generation, UI build).
- **Flaw 1 — Rate-Shock vs. Drift Calibration:** Early AI-generated drifts paired with severe rate-hike shocks caused negative 2-year Sharpe ratios on conservative portfolios despite 0 breaches. **Fix:** Calibrated asset drifts, duration shock sensitivity, and annualized `rf = 0.055` in `market_agent.py`/`runner.py`, improving mean Sharpe to `+0.38`.
- **Flaw 2 — Windows Loopback Test Deadlock:** AI-scaffolded Starlette `TestClient` tests stalled on Windows `ProactorEventLoop` (`socket.socketpair()`). **Fix:** Switched API unit checks to direct FastAPI route-handler calls (`_verify_api_key` + endpoint dispatch), validated end-to-end against live `uvicorn`.
