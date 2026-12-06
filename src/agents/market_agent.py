from __future__ import annotations

import math
import random
from dataclasses import dataclass

from src.models import AssetSpec

DEFAULT_UNIVERSE: dict[str, AssetSpec] = {
    "TBILL_91D": AssetSpec(
        ticker="TBILL_91D",
        name="91-Day Sovereign T-Bill",
        asset_class="CASH",
        sector="SOVEREIGN_LIQUID",
        rating="AAA",
        risk_tier=1,
        duration_years=0.25,
        annual_drift=0.068,
        annual_vol=0.008,
    ),
    "GSEC_10Y": AssetSpec(
        ticker="GSEC_10Y",
        name="10Y Indian Government Bond",
        asset_class="GOVT_BOND",
        sector="SOVEREIGN",
        rating="AAA",
        risk_tier=1,
        duration_years=7.2,
        annual_drift=0.082,
        annual_vol=0.048,
    ),
    "CORP_AAA": AssetSpec(
        ticker="CORP_AAA",
        name="PSU & Top-Tier Corporate AAA Bond",
        asset_class="CORP_BOND",
        sector="INFRA_FINANCE",
        rating="AAA",
        risk_tier=2,
        duration_years=4.2,
        annual_drift=0.088,
        annual_vol=0.042,
    ),
    "CORP_AA": AssetSpec(
        ticker="CORP_AA",
        name="NBFC Corporate AA Debt",
        asset_class="CORP_BOND",
        sector="FINANCIAL_SERVICES",
        rating="AA",
        risk_tier=3,
        duration_years=3.1,
        annual_drift=0.102,
        annual_vol=0.065,
    ),
    "COAL_FF": AssetSpec(
        ticker="COAL_FF",
        name="Thermal Power & Coal Corporate Debt",
        asset_class="CORP_BOND",
        sector="FOSSIL_FUEL",
        rating="A",
        risk_tier=3,
        duration_years=3.5,
        annual_drift=0.106,
        annual_vol=0.085,
    ),
    "HY_CREDIT": AssetSpec(
        ticker="HY_CREDIT",
        name="High-Yield Structured Credit Pool",
        asset_class="HIGH_YIELD",
        sector="STRUCTURED_CREDIT",
        rating="BBB",
        risk_tier=5,
        duration_years=2.4,
        annual_drift=0.132,
        annual_vol=0.145,
    ),
    "NIFTY_EQ": AssetSpec(
        ticker="NIFTY_EQ",
        name="Large-Cap Equity Index",
        asset_class="EQUITY",
        sector="BROAD_EQUITY",
        rating="AA",
        risk_tier=4,
        duration_years=0.0,
        annual_drift=0.148,
        annual_vol=0.16,
    ),
}


@dataclass
class MarketDay:
    day_index: int
    regime: str
    prices: dict[str, float]
    returns: dict[str, float]


class MarketRegimeAgent:
    """
    Simulates a 2-year (504 trading day) correlated multi-asset market path
    across three distinct macro regimes: EXPANSION, RATE_HIKE_SHOCK, and RECOVERY.
    """

    def __init__(self, universe: dict[str, AssetSpec] | None = None, seed: int = 20261206) -> None:
        self.universe = universe or DEFAULT_UNIVERSE
        self.seed = seed

    def simulate_horizon(self, trading_days: int = 504) -> list[MarketDay]:
        rng = random.Random(self.seed)
        dt = 1.0 / 252.0
        sqrt_dt = math.sqrt(dt)
        prices = {t: spec.initial_price for t, spec in self.universe.items()}
        timeline: list[MarketDay] = []

        for day in range(trading_days):
            if day < 170:
                regime = "EXPANSION"
                rate_shock = 0.0
                vol_mult = 0.9
                eq_bias = 0.02
            elif day < 270:
                regime = "RATE_HIKE_SHOCK"
                rate_shock = -0.00028  # RBI tightening compresses long-duration bond prices
                vol_mult = 1.35
                eq_bias = -0.05
            else:
                regime = "RECOVERY"
                rate_shock = 0.00018
                vol_mult = 1.0
                eq_bias = 0.04

            macro_factor = rng.gauss(0.0, 1.0)
            day_returns: dict[str, float] = {}
            new_prices: dict[str, float] = {}

            for ticker, spec in self.universe.items():
                idio = rng.gauss(0.0, 1.0)
                if spec.asset_class == "CASH":
                    daily_ret = (spec.annual_drift + (0.015 if regime == "RATE_HIKE_SHOCK" else 0.0)) * dt + spec.annual_vol * sqrt_dt * idio * 0.25
                elif spec.asset_class == "EQUITY":
                    z = 0.72 * macro_factor + 0.69 * idio
                    daily_ret = (spec.annual_drift + eq_bias) * dt + (spec.annual_vol * vol_mult) * sqrt_dt * z
                else:
                    # Bond price impacted by duration * rate shock + credit factor
                    z = 0.55 * macro_factor + 0.83 * idio
                    dur_impact = rate_shock * (spec.duration_years / 5.0)
                    daily_ret = spec.annual_drift * dt + dur_impact + (spec.annual_vol * vol_mult) * sqrt_dt * z

                daily_ret = max(-0.08, min(0.08, daily_ret))
                prev = prices[ticker]
                nxt = round(max(10.0, prev * (1.0 + daily_ret)), 4)
                new_prices[ticker] = nxt
                day_returns[ticker] = (nxt / prev) - 1.0

            prices = new_prices
            timeline.append(MarketDay(day_index=day, regime=regime, prices=prices, returns=day_returns))

        return timeline
