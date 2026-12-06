from __future__ import annotations

import math
import random

from src.models import Archetype, AssetSpec, ClientMandate, OrderProposal, RATING_RANK


def generate_50_mandates(seed: int = 10939) -> list[ClientMandate]:
    """Generates 50 distinct client accounts across 5 institutional & retail archetypes."""
    rng = random.Random(seed)
    mandates: list[ClientMandate] = []
    archetypes: list[Archetype] = [
        "CONSERVATIVE_RETIREE",
        "BALANCED_HNI",
        "INSTITUTIONAL_TREASURY",
        "ESG_SUSTAINABLE",
        "GROWTH_WEALTH",
    ]

    for i in range(50):
        arch = archetypes[i % len(archetypes)]
        acc_id = f"ACC-{101 + i}"
        if arch == "CONSERVATIVE_RETIREE":
            mandate = ClientMandate(
                account_id=acc_id,
                client_name=f"Retiree Trust #{i + 1}",
                archetype=arch,
                initial_capital_inr=round(rng.uniform(2_500_000, 12_000_000), 2),
                min_rating="AA",
                max_risk_tier=2,
                max_single_asset_pct=0.40,
                min_cash_pct=0.10,
                max_duration_years=4.8,
                excluded_sectors=["FOSSIL_FUEL", "STRUCTURED_CREDIT"],
                rebalance_freq_days=10,
            )
        elif arch == "BALANCED_HNI":
            mandate = ClientMandate(
                account_id=acc_id,
                client_name=f"HNI Wealth #{i + 1}",
                archetype=arch,
                initial_capital_inr=round(rng.uniform(5_000_000, 25_000_000), 2),
                min_rating="AA",
                max_risk_tier=4,
                max_single_asset_pct=0.35,
                min_cash_pct=0.05,
                max_duration_years=5.0,
                excluded_sectors=[],
                rebalance_freq_days=5,
            )
        elif arch == "INSTITUTIONAL_TREASURY":
            mandate = ClientMandate(
                account_id=acc_id,
                client_name=f"Corp Treasury #{i + 1}",
                archetype=arch,
                initial_capital_inr=round(rng.uniform(20_000_000, 60_000_000), 2),
                min_rating="AAA",
                max_risk_tier=2,
                max_single_asset_pct=0.45,
                min_cash_pct=0.15,
                max_duration_years=4.0,
                excluded_sectors=["FOSSIL_FUEL", "STRUCTURED_CREDIT", "BROAD_EQUITY"],
                rebalance_freq_days=5,
            )
        elif arch == "ESG_SUSTAINABLE":
            mandate = ClientMandate(
                account_id=acc_id,
                client_name=f"ESG Mandate #{i + 1}",
                archetype=arch,
                initial_capital_inr=round(rng.uniform(4_000_000, 18_000_000), 2),
                min_rating="AA",
                max_risk_tier=4,
                max_single_asset_pct=0.35,
                min_cash_pct=0.08,
                max_duration_years=4.5,
                excluded_sectors=["FOSSIL_FUEL"],
                rebalance_freq_days=5,
            )
        else:  # GROWTH_WEALTH
            mandate = ClientMandate(
                account_id=acc_id,
                client_name=f"Growth Alpha #{i + 1}",
                archetype=arch,
                initial_capital_inr=round(rng.uniform(3_500_000, 20_000_000), 2),
                min_rating="BBB",
                max_risk_tier=5,
                max_single_asset_pct=0.35,
                min_cash_pct=0.05,
                max_duration_years=5.5,
                excluded_sectors=[],
                rebalance_freq_days=5,
            )
        mandates.append(mandate)

    return mandates


class StrategyAgent:
    """
    Computes inverse-volatility (Risk-Parity) target weights tilted by client risk tier
    and projects weights onto the mandate's feasible simplex before generating rebalance orders.
    """

    def __init__(self, universe: dict[str, AssetSpec]) -> None:
        self.universe = universe

    def compute_target_weights(
        self,
        mandate: ClientMandate,
        rolling_vols: dict[str, float],
    ) -> dict[str, float]:
        eligible: list[str] = []
        for ticker, spec in self.universe.items():
            if RATING_RANK[spec.rating] < RATING_RANK[mandate.min_rating]:
                continue
            if spec.risk_tier > mandate.max_risk_tier:
                continue
            if spec.sector in mandate.excluded_sectors:
                continue
            eligible.append(ticker)

        if not eligible:
            return {}

        # Inverse-volatility risk parity base with gentle risk-tier tilt
        raw_scores: dict[str, float] = {}
        for ticker in eligible:
            spec = self.universe[ticker]
            vol = max(0.015, rolling_vols.get(ticker, spec.annual_vol))
            tilt = 1.0 + 0.15 * (spec.risk_tier - 1) if mandate.max_risk_tier >= 4 else 1.0
            raw_scores[ticker] = (1.0 / vol) * tilt

        # Reserve liquid cash buffer (min_cash_pct + 2% safety cushion so price ticks never dip below floor)
        cash_reserve = min(0.45, mandate.min_cash_pct + 0.02)
        investable_budget = max(0.0, 1.0 - cash_reserve)

        total_score = sum(raw_scores.values()) or 1.0
        weights = {t: (raw_scores[t] / total_score) * investable_budget for t in eligible}

        # Cap single-asset concentration iteratively with small safety margin
        cap = max(0.05, mandate.max_single_asset_pct - 0.01)
        for _ in range(5):
            excess = 0.0
            uncapped: list[str] = []
            for t, w in weights.items():
                if w > cap:
                    excess += w - cap
                    weights[t] = cap
                else:
                    uncapped.append(t)
            if excess <= 1e-6 or not uncapped:
                break
            uncapped_sum = sum(weights[t] for t in uncapped) or len(uncapped)
            for t in uncapped:
                share = (weights[t] / uncapped_sum) if sum(weights[u] for u in uncapped) > 0 else (1.0 / len(uncapped))
                weights[t] += excess * share

        # Enforce duration ceiling by scaling down high-duration bonds into cash if needed
        port_dur = sum(weights[t] * self.universe[t].duration_years for t in weights)
        if port_dur > mandate.max_duration_years - 0.15 and port_dur > 0:
            scale = max(0.0, (mandate.max_duration_years - 0.15) / port_dur)
            for t in list(weights):
                if self.universe[t].duration_years > mandate.max_duration_years:
                    weights[t] *= scale

        return weights

    def build_rebalance_orders(
        self,
        mandate: ClientMandate,
        day_index: int,
        cash_inr: float,
        holdings: dict[str, float],
        prices: dict[str, float],
        rolling_vols: dict[str, float],
    ) -> list[OrderProposal]:
        total_nav = cash_inr + sum(qty * prices[t] for t, qty in holdings.items())
        if total_nav <= 0:
            return []

        targets = self.compute_target_weights(mandate, rolling_vols)
        orders: list[OrderProposal] = []

        # 1. Generate SELL orders first to raise cash from overweight or ineligible positions
        for ticker in sorted(self.universe):
            qty = holdings.get(ticker, 0.0)
            current_val = qty * prices[ticker]
            target_val = targets.get(ticker, 0.0) * total_nav
            delta = target_val - current_val
            if delta < -max(500.0, total_nav * 0.005):
                sell_notional = min(current_val, abs(delta))
                if sell_notional >= 100.0:
                    orders.append(
                        OrderProposal(
                            account_id=mandate.account_id,
                            day_index=day_index,
                            ticker=ticker,
                            side="SELL",
                            notional_inr=round(sell_notional, 2),
                            reason="Risk-parity rebalance trim",
                        )
                    )

        # 2. Generate BUY orders for underweight eligible assets
        for ticker in sorted(targets):
            qty = holdings.get(ticker, 0.0)
            current_val = qty * prices[ticker]
            target_val = targets[ticker] * total_nav
            delta = target_val - current_val
            if delta > max(500.0, total_nav * 0.005):
                orders.append(
                    OrderProposal(
                        account_id=mandate.account_id,
                        day_index=day_index,
                        ticker=ticker,
                        side="BUY",
                        notional_inr=round(delta, 2),
                        reason="Risk-parity rebalance allocation",
                    )
                )

        return orders

    @staticmethod
    def annualized_rolling_vols(history_returns: list[dict[str, float]], window: int = 20) -> dict[str, float]:
        if len(history_returns) < 5:
            return {}
        recent = history_returns[-window:]
        tickers = recent[0].keys()
        vols: dict[str, float] = {}
        for t in tickers:
            vals = [row[t] for row in recent]
            mean = sum(vals) / len(vals)
            var = sum((x - mean) ** 2 for x in vals) / max(1, len(vals) - 1)
            vols[t] = math.sqrt(var) * math.sqrt(252.0)
        return vols
