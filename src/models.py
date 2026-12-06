from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

Archetype = Literal[
    "CONSERVATIVE_RETIREE",
    "BALANCED_HNI",
    "INSTITUTIONAL_TREASURY",
    "ESG_SUSTAINABLE",
    "GROWTH_WEALTH",
]

CreditRating = Literal["AAA", "AA", "A", "BBB"]

RATING_RANK: dict[CreditRating, int] = {
    "AAA": 4,
    "AA": 3,
    "A": 2,
    "BBB": 1,
}


class AssetSpec(BaseModel):
    ticker: str
    name: str
    asset_class: Literal["CASH", "GOVT_BOND", "CORP_BOND", "HIGH_YIELD", "EQUITY"]
    sector: str
    rating: CreditRating
    risk_tier: int = Field(ge=1, le=5)  # 1 = safest (T-Bills/G-Sec), 5 = highest risk
    duration_years: float = Field(ge=0.0)
    annual_drift: float
    annual_vol: float
    initial_price: float = 100.0


class ClientMandate(BaseModel):
    account_id: str
    client_name: str
    archetype: Archetype
    initial_capital_inr: float = Field(gt=0)
    min_rating: CreditRating
    max_risk_tier: int = Field(ge=1, le=5)
    max_single_asset_pct: float = Field(gt=0, le=1.0)
    min_cash_pct: float = Field(ge=0.0, le=0.5)
    max_duration_years: float = Field(gt=0.0)
    excluded_sectors: list[str] = Field(default_factory=list)
    rebalance_freq_days: int = Field(default=5, ge=1)


class OrderProposal(BaseModel):
    account_id: str
    day_index: int
    ticker: str
    side: Literal["BUY", "SELL"]
    notional_inr: float = Field(gt=0)
    reason: str = "Scheduled rebalance"


class ComplianceDecision(BaseModel):
    approved: bool
    violations: list[str] = Field(default_factory=list)
    reason: str


class AccountMetrics(BaseModel):
    account_id: str
    client_name: str
    archetype: Archetype
    initial_capital_inr: float
    final_nav_inr: float
    total_return_pct: float
    cagr_pct: float
    annualized_vol_pct: float
    sharpe_ratio: float
    max_drawdown_pct: float
    trades_executed: int
    rogue_orders_blocked: int
    compliance_breaches: int
    chain_intact: bool


class SimulationSummary(BaseModel):
    total_accounts: int
    trading_days: int
    total_daily_checks: int
    total_compliance_breaches: int
    total_trades_executed: int
    total_rogue_proposals_blocked: int
    total_aum_initial_inr: float
    total_aum_final_inr: float
    avg_sharpe_ratio: float
    elapsed_ms: float
    all_hash_chains_intact: bool
    accounts: list[AccountMetrics]
