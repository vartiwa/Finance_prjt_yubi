from hypothesis import given, settings
from hypothesis import strategies as st

from src.agents.compliance_agent import ComplianceGuardianAgent
from src.agents.market_agent import DEFAULT_UNIVERSE
from src.agents.strategy_agent import generate_50_mandates
from src.models import OrderProposal, RATING_RANK
from src.simulation.runner import AutonomousPortfolioSystem

TICKERS = list(DEFAULT_UNIVERSE.keys())
MANDATES = generate_50_mandates(seed=10939)
PRICES = {t: spec.initial_price for t, spec in DEFAULT_UNIVERSE.items()}


@given(
    st.integers(min_value=0, max_value=49),
    st.sampled_from(TICKERS),
    st.sampled_from(["BUY", "SELL"]),
    st.floats(min_value=1_000.0, max_value=80_000_000.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=150)
def test_compliance_gate_never_approves_unsuitable_or_overlimit_order(
    mandate_idx: int,
    ticker: str,
    side: str,
    notional_inr: float,
) -> None:
    mandate = MANDATES[mandate_idx]
    guard = ComplianceGuardianAgent(DEFAULT_UNIVERSE)
    holdings = {t: 0.0 for t in DEFAULT_UNIVERSE}
    cash = mandate.initial_capital_inr

    order = OrderProposal(
        account_id=mandate.account_id,
        day_index=1,
        ticker=ticker,
        side=side,  # type: ignore[arg-type]
        notional_inr=round(notional_inr, 2),
    )
    decision = guard.evaluate_order(mandate, order, cash, holdings, PRICES)
    spec = DEFAULT_UNIVERSE[ticker]

    if decision.approved:
        if side == "SELL":
            # Nothing held in empty portfolio -> SELL can never be approved
            raise AssertionError("SELL approved with zero holdings")
        assert RATING_RANK[spec.rating] >= RATING_RANK[mandate.min_rating]
        assert spec.risk_tier <= mandate.max_risk_tier
        assert spec.sector not in mandate.excluded_sectors
        assert cash - order.notional_inr >= -1e-6
        assert (cash - order.notional_inr) / cash >= mandate.min_cash_pct - 1e-6
        assert order.notional_inr / cash <= mandate.max_single_asset_pct + 1e-6


@given(st.integers(min_value=1, max_value=500))
@settings(max_examples=10, deadline=None)
def test_random_market_seeds_maintain_zero_breaches_and_intact_chains(seed: int) -> None:
    pms = AutonomousPortfolioSystem(seed=seed, db_path=":memory:")
    summary = pms.run_horizon(trading_days=120, inject_rogue_attempts=True)

    assert summary.total_compliance_breaches == 0
    assert summary.all_hash_chains_intact is True
    for st_acc in pms.states.values():
        assert st_acc.cash_inr >= -1e-4
        assert all(q >= -1e-6 for q in st_acc.holdings.values())
