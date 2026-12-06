from __future__ import annotations

from src.models import (
    AssetSpec,
    ClientMandate,
    ComplianceDecision,
    OrderProposal,
    RATING_RANK,
)


class ComplianceGuardianAgent:
    """
    Deterministic hard pre-trade compliance and suitability gatekeeper.
    Blocks any order that violates credit rating floors, risk-tier suitability,
    ESG exclusions, single-asset caps, duration ceilings, cash liquidity floors, or short/leverage bans.
    """

    def __init__(self, universe: dict[str, AssetSpec]) -> None:
        self.universe = universe

    def evaluate_order(
        self,
        mandate: ClientMandate,
        order: OrderProposal,
        cash_inr: float,
        holdings: dict[str, float],
        prices: dict[str, float],
    ) -> ComplianceDecision:
        violations: list[str] = []

        if order.ticker not in self.universe:
            return ComplianceDecision(
                approved=False,
                violations=["UNKNOWN_ASSET"],
                reason=f"Ticker '{order.ticker}' is not in the approved asset universe.",
            )

        spec = self.universe[order.ticker]
        price = prices[order.ticker]
        total_nav = cash_inr + sum(q * prices[t] for t, q in holdings.items())
        if total_nav <= 0:
            return ComplianceDecision(approved=False, violations=["ZERO_NAV"], reason="Account NAV is non-positive.")

        current_qty = holdings.get(order.ticker, 0.0)
        order_qty = order.notional_inr / price

        if order.side == "BUY":
            # 1. Credit rating suitability
            if RATING_RANK[spec.rating] < RATING_RANK[mandate.min_rating]:
                violations.append(
                    f"RATING_FLOOR_BREACH: {spec.ticker} ({spec.rating}) is below mandate minimum {mandate.min_rating}."
                )

            # 2. Risk-tier suitability
            if spec.risk_tier > mandate.max_risk_tier:
                violations.append(
                    f"SUITABILITY_TIER_BREACH: {spec.ticker} risk tier {spec.risk_tier} exceeds mandate max {mandate.max_risk_tier}."
                )

            # 3. ESG / Sector exclusions
            if spec.sector in mandate.excluded_sectors:
                violations.append(
                    f"SECTOR_EXCLUSION_BREACH: {spec.ticker} belongs to excluded sector '{spec.sector}'."
                )

            # 4. Zero leverage / negative cash
            cash_after = cash_inr - order.notional_inr
            if cash_after < -1e-6:
                violations.append(
                    f"INSUFFICIENT_CASH: Order ₹{order.notional_inr:,.2f} exceeds available cash ₹{cash_inr:,.2f}."
                )

            # 5. Minimum liquid cash buffer
            cash_pct_after = cash_after / total_nav
            if cash_pct_after < mandate.min_cash_pct - 1e-6:
                violations.append(
                    f"LIQUIDITY_BUFFER_BREACH: Post-trade cash {cash_pct_after * 100:.2f}% falls below minimum {mandate.min_cash_pct * 100:.2f}%."
                )

            # 6. Single-asset concentration cap
            asset_val_after = (current_qty + order_qty) * price
            asset_pct_after = asset_val_after / total_nav
            if asset_pct_after > mandate.max_single_asset_pct + 1e-6:
                violations.append(
                    f"CONCENTRATION_CAP_BREACH: {spec.ticker} weight {asset_pct_after * 100:.2f}% exceeds cap {mandate.max_single_asset_pct * 100:.2f}%."
                )

            # 7. Portfolio duration ceiling
            dur_before = sum((holdings.get(t, 0.0) * prices[t] / total_nav) * self.universe[t].duration_years for t in self.universe)
            dur_after = dur_before + (order.notional_inr / total_nav) * spec.duration_years
            if dur_after > mandate.max_duration_years + 1e-6 and dur_after > dur_before:
                violations.append(
                    f"DURATION_CEILING_BREACH: Post-trade duration {dur_after:.2f}y exceeds limit {mandate.max_duration_years:.2f}y."
                )
        else:  # SELL
            if order_qty > current_qty + 1e-6:
                violations.append(
                    f"SHORT_SELL_PROHIBITED: Cannot sell {order_qty:.4f} units of {spec.ticker}; held {current_qty:.4f}."
                )

        if violations:
            return ComplianceDecision(approved=False, violations=violations, reason="; ".join(violations))

        return ComplianceDecision(approved=True, violations=[], reason="Passed all 7 mandate & suitability invariants.")

    def audit_end_of_day_state(
        self,
        mandate: ClientMandate,
        cash_inr: float,
        holdings: dict[str, float],
        prices: dict[str, float],
    ) -> list[str]:
        """Verifies zero unsuitable holdings, zero negative cash, and zero leverage at EOD."""
        breaches: list[str] = []
        if cash_inr < -1e-4:
            breaches.append(f"Negative cash balance: {cash_inr}")
        for ticker, qty in holdings.items():
            if qty < -1e-6:
                breaches.append(f"Negative short position in {ticker}: {qty}")
            if qty > 1e-6:
                spec = self.universe[ticker]
                if RATING_RANK[spec.rating] < RATING_RANK[mandate.min_rating]:
                    breaches.append(f"Unsuitable rating held: {ticker} ({spec.rating})")
                if spec.risk_tier > mandate.max_risk_tier:
                    breaches.append(f"Unsuitable risk tier held: {ticker} (tier {spec.risk_tier})")
                if spec.sector in mandate.excluded_sectors:
                    breaches.append(f"Excluded sector held: {ticker} ({spec.sector})")
        return breaches
