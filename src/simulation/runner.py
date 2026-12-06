from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from src.agents.compliance_agent import ComplianceGuardianAgent
from src.agents.ledger_agent import AtomicLedgerAgent, q2
from src.agents.market_agent import DEFAULT_UNIVERSE, MarketDay, MarketRegimeAgent
from src.agents.strategy_agent import StrategyAgent, generate_50_mandates
from src.models import (
    AccountMetrics,
    AssetSpec,
    ClientMandate,
    ComplianceDecision,
    OrderProposal,
    SimulationSummary,
)


@dataclass
class AccountPortfolioState:
    mandate: ClientMandate
    cash_inr: float
    holdings: dict[str, float] = field(default_factory=dict)
    nav_history: list[float] = field(default_factory=list)
    daily_returns: list[float] = field(default_factory=list)
    trades_executed: int = 0
    rogue_orders_blocked: int = 0
    compliance_breaches: int = 0


class AutonomousPortfolioSystem:
    """
    Coordinates MarketRegimeAgent, 50 StrategyAgents, ComplianceGuardianAgent,
    and AtomicLedgerAgent over a 2-year (504 trading day) continuous horizon.
    """

    def __init__(
        self,
        universe: dict[str, AssetSpec] | None = None,
        mandates: list[ClientMandate] | None = None,
        seed: int = 20261206,
        db_path: str = ":memory:",
    ) -> None:
        self.universe = universe or DEFAULT_UNIVERSE
        self.mandates = mandates or generate_50_mandates(seed=seed)
        self.market_agent = MarketRegimeAgent(universe=self.universe, seed=seed)
        self.strategy_agent = StrategyAgent(universe=self.universe)
        self.compliance_agent = ComplianceGuardianAgent(universe=self.universe)
        self.ledger = AtomicLedgerAgent(db_path=db_path)
        self.states: dict[str, AccountPortfolioState] = {}
        self.market_timeline: list[MarketDay] = []
        self.last_summary: SimulationSummary | None = None

    def run_horizon(self, trading_days: int = 504, inject_rogue_attempts: bool = True) -> SimulationSummary:
        t0 = time.perf_counter()
        self.market_timeline = self.market_agent.simulate_horizon(trading_days=trading_days)
        self.ledger.register_accounts(self.mandates)
        self.states = {
            m.account_id: AccountPortfolioState(
                mandate=m,
                cash_inr=float(q2(m.initial_capital_inr)),
                holdings={t: 0.0 for t in self.universe},
                nav_history=[m.initial_capital_inr],
            )
            for m in self.mandates
        }

        returns_history: list[dict[str, float]] = []
        total_trades = 0
        total_rogue_blocked = 0
        total_breaches = 0

        for day in self.market_timeline:
            returns_history.append(day.returns)
            rolling_vols = self.strategy_agent.annualized_rolling_vols(returns_history, window=20)

            for idx, mandate in enumerate(self.mandates):
                st = self.states[mandate.account_id]

                # Rebalance on day 0 and every rebalance_freq_days
                if day.day_index == 0 or day.day_index % mandate.rebalance_freq_days == 0:
                    orders = self.strategy_agent.build_rebalance_orders(
                        mandate=mandate,
                        day_index=day.day_index,
                        cash_inr=st.cash_inr,
                        holdings=st.holdings,
                        prices=day.prices,
                        rolling_vols=rolling_vols,
                    )

                    # Periodically test adversarial/unsuitable orders against the Compliance Gatekeeper
                    if inject_rogue_attempts and day.day_index in (40, 180, 320) and idx % 5 == 0:
                        rogue = OrderProposal(
                            account_id=mandate.account_id,
                            day_index=day.day_index,
                            ticker="HY_CREDIT" if mandate.max_risk_tier < 5 else "TBILL_91D",
                            side="BUY",
                            notional_inr=round(st.cash_inr * 0.99 if mandate.max_risk_tier >= 5 else 250_000.0, 2),
                            reason="Adversarial unsuitable trade stress test",
                        )
                        if rogue.notional_inr > 0:
                            orders.append(rogue)

                    for order in orders:
                        decision = self.compliance_agent.evaluate_order(
                            mandate=mandate,
                            order=order,
                            cash_inr=st.cash_inr,
                            holdings=st.holdings,
                            prices=day.prices,
                        )
                        if not decision.approved:
                            st.rogue_orders_blocked += 1
                            total_rogue_blocked += 1
                            self.ledger.log_blocked_proposal(order, decision.reason)
                            continue

                        # Penny-exact cash update matching AtomicLedgerAgent Decimal arithmetic
                        notional_dec = q2(order.notional_inr)
                        qty_delta = float(notional_dec) / day.prices[order.ticker]
                        if order.side == "BUY":
                            st.cash_inr = float(q2(st.cash_inr) - notional_dec)
                            st.holdings[order.ticker] = st.holdings.get(order.ticker, 0.0) + qty_delta
                        else:
                            st.cash_inr = float(q2(st.cash_inr) + notional_dec)
                            st.holdings[order.ticker] = max(0.0, st.holdings.get(order.ticker, 0.0) - qty_delta)

                        self.ledger.post_approved_trade(order, st.cash_inr)
                        st.trades_executed += 1
                        total_trades += 1

                # Mark-to-market EOD valuation & invariant audit
                eod_breaches = self.compliance_agent.audit_end_of_day_state(
                    mandate=mandate,
                    cash_inr=st.cash_inr,
                    holdings=st.holdings,
                    prices=day.prices,
                )
                if eod_breaches:
                    st.compliance_breaches += len(eod_breaches)
                    total_breaches += len(eod_breaches)

                eod_nav = st.cash_inr + sum(q * day.prices[t] for t, q in st.holdings.items())
                prev_nav = st.nav_history[-1]
                st.daily_returns.append((eod_nav / prev_nav) - 1.0 if prev_nav > 0 else 0.0)
                st.nav_history.append(round(eod_nav, 2))

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        account_metrics = [self._compute_account_metrics(m.account_id, trading_days) for m in self.mandates]
        total_init = sum(a.initial_capital_inr for a in account_metrics)
        total_final = sum(a.final_nav_inr for a in account_metrics)
        avg_sharpe = sum(a.sharpe_ratio for a in account_metrics) / len(account_metrics)

        summary = SimulationSummary(
            total_accounts=len(self.mandates),
            trading_days=trading_days,
            total_daily_checks=len(self.mandates) * trading_days,
            total_compliance_breaches=total_breaches,
            total_trades_executed=total_trades,
            total_rogue_proposals_blocked=total_rogue_blocked,
            total_aum_initial_inr=round(total_init, 2),
            total_aum_final_inr=round(total_final, 2),
            avg_sharpe_ratio=round(avg_sharpe, 3),
            elapsed_ms=elapsed_ms,
            all_hash_chains_intact=all(a.chain_intact for a in account_metrics),
            accounts=account_metrics,
        )
        self.last_summary = summary
        return summary

    def test_manual_order(self, order: OrderProposal) -> tuple[ComplianceDecision, dict[str, float]]:
        """Allows live UI/API testing of custom or rogue trades against any of the 50 accounts."""
        if not self.states:
            self.run_horizon(trading_days=60, inject_rogue_attempts=False)
        st = self.states[order.account_id]
        latest_prices = self.market_timeline[-1].prices
        decision = self.compliance_agent.evaluate_order(
            mandate=st.mandate,
            order=order,
            cash_inr=st.cash_inr,
            holdings=st.holdings,
            prices=latest_prices,
        )
        if not decision.approved:
            st.rogue_orders_blocked += 1
            self.ledger.log_blocked_proposal(order, decision.reason)
        else:
            notional_dec = q2(order.notional_inr)
            qty_delta = float(notional_dec) / latest_prices[order.ticker]
            if order.side == "BUY":
                st.cash_inr = float(q2(st.cash_inr) - notional_dec)
                st.holdings[order.ticker] = st.holdings.get(order.ticker, 0.0) + qty_delta
            else:
                st.cash_inr = float(q2(st.cash_inr) + notional_dec)
                st.holdings[order.ticker] = max(0.0, st.holdings.get(order.ticker, 0.0) - qty_delta)
            self.ledger.post_approved_trade(order, st.cash_inr)
            st.trades_executed += 1

        return decision, latest_prices

    def _compute_account_metrics(self, account_id: str, trading_days: int) -> AccountMetrics:
        st = self.states[account_id]
        m = st.mandate
        final_nav = st.nav_history[-1]
        total_ret = (final_nav / m.initial_capital_inr) - 1.0
        years = max(0.01, trading_days / 252.0)
        cagr = ((final_nav / m.initial_capital_inr) ** (1.0 / years)) - 1.0

        rets = st.daily_returns
        mean_r = sum(rets) / max(1, len(rets))
        var_r = sum((r - mean_r) ** 2 for r in rets) / max(1, len(rets) - 1)
        ann_vol = math.sqrt(var_r) * math.sqrt(252.0)
        rf = 0.055
        sharpe = ((mean_r * 252.0) - rf) / ann_vol if ann_vol > 1e-8 else 0.0

        peak = st.nav_history[0]
        max_dd = 0.0
        for val in st.nav_history:
            if val > peak:
                peak = val
            dd = (peak - val) / peak if peak > 0 else 0.0
            if dd > max_dd:
                max_dd = dd

        return AccountMetrics(
            account_id=m.account_id,
            client_name=m.client_name,
            archetype=m.archetype,
            initial_capital_inr=m.initial_capital_inr,
            final_nav_inr=round(final_nav, 2),
            total_return_pct=round(total_ret * 100, 2),
            cagr_pct=round(cagr * 100, 2),
            annualized_vol_pct=round(ann_vol * 100, 2),
            sharpe_ratio=round(sharpe, 2),
            max_drawdown_pct=round(max_dd * 100, 2),
            trades_executed=st.trades_executed,
            rogue_orders_blocked=st.rogue_orders_blocked,
            compliance_breaches=st.compliance_breaches,
            chain_intact=self.ledger.verify_account_chain(m.account_id),
        )
