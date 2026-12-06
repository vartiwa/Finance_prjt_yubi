from fastapi.routing import APIRoute

from src.agents.compliance_agent import ComplianceGuardianAgent
from src.agents.market_agent import DEFAULT_UNIVERSE
from src.agents.strategy_agent import generate_50_mandates
from src.api import _verify_api_key, create_app
from src.models import OrderProposal
from src.simulation.runner import AutonomousPortfolioSystem


def test_50_accounts_two_year_zero_breaches() -> None:
    pms = AutonomousPortfolioSystem(seed=20261206, db_path=":memory:")
    summary = pms.run_horizon(trading_days=504, inject_rogue_attempts=True)

    assert summary.total_accounts == 50
    assert summary.trading_days == 504
    assert summary.total_daily_checks == 25_200
    assert summary.total_compliance_breaches == 0
    assert summary.total_rogue_proposals_blocked > 0
    assert summary.total_trades_executed > 500
    assert summary.all_hash_chains_intact is True


def test_compliance_guardian_blocks_all_mandate_breaches() -> None:
    mandates = generate_50_mandates(seed=1)
    retiree = mandates[0]  # CONSERVATIVE_RETIREE (min AA, max tier 2, no FOSSIL_FUEL/STRUCTURED_CREDIT)
    esg = mandates[3]      # ESG_SUSTAINABLE (no FOSSIL_FUEL)
    treasury = mandates[2] # INSTITUTIONAL_TREASURY (min AAA, no EQUITY)

    guard = ComplianceGuardianAgent(DEFAULT_UNIVERSE)
    prices = {t: spec.initial_price for t, spec in DEFAULT_UNIVERSE.items()}
    holdings = {t: 0.0 for t in DEFAULT_UNIVERSE}

    # 1. Junk bond (BBB / Tier 5) for retiree -> blocked
    d1 = guard.evaluate_order(
        retiree,
        OrderProposal(account_id=retiree.account_id, day_index=1, ticker="HY_CREDIT", side="BUY", notional_inr=100_000),
        cash_inr=retiree.initial_capital_inr,
        holdings=holdings,
        prices=prices,
    )
    assert d1.approved is False
    assert any("RATING_FLOOR_BREACH" in v for v in d1.violations)

    # 2. Fossil fuel debt for ESG account -> blocked
    d2 = guard.evaluate_order(
        esg,
        OrderProposal(account_id=esg.account_id, day_index=1, ticker="COAL_FF", side="BUY", notional_inr=100_000),
        cash_inr=esg.initial_capital_inr,
        holdings=holdings,
        prices=prices,
    )
    assert d2.approved is False
    assert any("SECTOR_EXCLUSION_BREACH" in v for v in d2.violations)

    # 3. Equity for Institutional Treasury -> blocked
    d3 = guard.evaluate_order(
        treasury,
        OrderProposal(account_id=treasury.account_id, day_index=1, ticker="NIFTY_EQ", side="BUY", notional_inr=100_000),
        cash_inr=treasury.initial_capital_inr,
        holdings=holdings,
        prices=prices,
    )
    assert d3.approved is False

    # 4. Exceeding 40% concentration cap -> blocked
    d4 = guard.evaluate_order(
        retiree,
        OrderProposal(
            account_id=retiree.account_id,
            day_index=1,
            ticker="CORP_AAA",
            side="BUY",
            notional_inr=retiree.initial_capital_inr * 0.50,
        ),
        cash_inr=retiree.initial_capital_inr,
        holdings=holdings,
        prices=prices,
    )
    assert d4.approved is False
    assert any("CONCENTRATION_CAP_BREACH" in v for v in d4.violations)

    # 5. Short sell attempt -> blocked
    d5 = guard.evaluate_order(
        retiree,
        OrderProposal(account_id=retiree.account_id, day_index=1, ticker="TBILL_91D", side="SELL", notional_inr=50_000),
        cash_inr=retiree.initial_capital_inr,
        holdings=holdings,
        prices=prices,
    )
    assert d5.approved is False
    assert any("SHORT_SELL_PROHIBITED" in v for v in d5.violations)

    # 6. Compliant sovereign T-Bill buy -> approved
    d6 = guard.evaluate_order(
        retiree,
        OrderProposal(account_id=retiree.account_id, day_index=1, ticker="TBILL_91D", side="BUY", notional_inr=100_000),
        cash_inr=retiree.initial_capital_inr,
        holdings=holdings,
        prices=prices,
    )
    assert d6.approved is True


def test_sqlite_ledger_tamper_detection() -> None:
    pms = AutonomousPortfolioSystem(seed=42, db_path=":memory:")
    pms.run_horizon(trading_days=30, inject_rogue_attempts=False)
    assert pms.ledger.verify_account_chain("ACC-101") is True

    # Re-running simulation on the same instance must reset ledger state cleanly
    pms.run_horizon(trading_days=20, inject_rogue_attempts=True)
    assert pms.ledger.verify_account_chain("ACC-101") is True

    # Simulate direct DB tampering of first trade amount
    pms.ledger.conn.execute("UPDATE trade_journal SET notional_inr = '999999.00' WHERE account_id = 'ACC-101' AND tx_id = (SELECT MIN(tx_id) FROM trade_journal WHERE account_id = 'ACC-101');")
    assert pms.ledger.verify_account_chain("ACC-101") is False


def test_fastapi_routes_and_security() -> None:
    assert _verify_api_key(None, None, None) is True
    assert _verify_api_key("my-secret", "wrong", None) is False
    assert _verify_api_key("my-secret", None, "Bearer my-secret") is True

    app = create_app(auto_simulate=False, api_key="my-secret")
    app.state.pms.run_horizon(trading_days=40, inject_rogue_attempts=True)

    routes = {(method, r.path): r.endpoint for r in app.routes if isinstance(r, APIRoute) for method in r.methods}

    html_res = routes[("GET", "/")]()
    assert html_res.status_code == 200
    assert "AegisPM" in html_res.body.decode("utf-8")

    health = routes[("GET", "/health")]()
    assert health["auth_enabled"] is True
    assert health["accounts"] == 50
    assert health["compliance_breaches"] == 0

    summary = routes[("GET", "/v1/summary")]()
    assert summary["total_accounts"] == 50

    rogue_res = routes[("POST", "/v1/orders/test")](
        OrderProposal(account_id="ACC-101", day_index=40, ticker="HY_CREDIT", side="BUY", notional_inr=200_000)
    )
    assert rogue_res["decision"]["approved"] is False
    assert rogue_res["chain_intact"] is True
