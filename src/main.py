from __future__ import annotations

import argparse
import json
import sys

import uvicorn

from src.models import OrderProposal
from src.simulation.runner import AutonomousPortfolioSystem


def run_cli_sim(days: int = 504) -> None:
    pms = AutonomousPortfolioSystem(seed=20261206, db_path=":memory:")
    summary = pms.run_horizon(trading_days=days, inject_rogue_attempts=True)

    print("\n=== AegisPM: 50-Account x 2-Year Autonomous Portfolio Simulation ===\n")
    compact = summary.model_dump(exclude={"accounts"})
    print(json.dumps(compact, indent=2))
    print("\nSample Client Accounts:")
    for acc in summary.accounts[:5]:
        print(
            f"  {acc.account_id} ({acc.archetype:<22}) | Init=₹{acc.initial_capital_inr:,.0f} "
            f"-> Final=₹{acc.final_nav_inr:,.0f} ({acc.total_return_pct:+.2f}%) "
            f"| Sharpe={acc.sharpe_ratio:.2f} | MaxDD={acc.max_drawdown_pct:.2f}% "
            f"| Breaches={acc.compliance_breaches} | Blocked={acc.rogue_orders_blocked} | ChainOK={acc.chain_intact}"
        )

    if summary.total_compliance_breaches != 0:
        print("INVARIANT FAILURE: Compliance breach detected!", file=sys.stderr)
        sys.exit(1)
    if not summary.all_hash_chains_intact:
        print("INVARIANT FAILURE: Hash chain verification failed!", file=sys.stderr)
        sys.exit(1)


def run_cli_demo() -> None:
    pms = AutonomousPortfolioSystem(seed=20261206, db_path=":memory:")
    pms.run_horizon(trading_days=60, inject_rogue_attempts=False)

    print("\n=== AegisPM Interactive Compliance Gate Demo ===\n")
    retiree = pms.mandates[0]  # CONSERVATIVE_RETIREE
    rogue = OrderProposal(
        account_id=retiree.account_id,
        day_index=60,
        ticker="HY_CREDIT",
        side="BUY",
        notional_inr=500_000.0,
        reason="Rogue junk-bond buy attempt",
    )
    decision, _ = pms.test_manual_order(rogue)
    print(f"[ROGUE ORDER] {retiree.account_id} ({retiree.archetype}) BUY HY_CREDIT ₹500,000")
    print(f"  Approved: {decision.approved} | Reason: {decision.reason}")

    valid = OrderProposal(
        account_id=retiree.account_id,
        day_index=60,
        ticker="GSEC_10Y",
        side="BUY",
        notional_inr=50_000.0,
        reason="Compliant sovereign 10Y G-Sec allocation",
    )
    decision2, _ = pms.test_manual_order(valid)
    print(f"\n[VALID ORDER] {retiree.account_id} ({retiree.archetype}) BUY GSEC_10Y ₹50,000")
    print(f"  Approved: {decision2.approved} | Reason: {decision2.reason}")


def main() -> None:
    parser = argparse.ArgumentParser(description="AegisPM — Autonomous Portfolio Management System (Problem 5)")
    parser.add_argument("--mode", choices=["sim", "demo", "server", "all"], default="sim")
    parser.add_argument("--days", type=int, default=504)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    if args.mode == "sim":
        run_cli_sim(args.days)
    elif args.mode == "demo":
        run_cli_demo()
    elif args.mode == "all":
        run_cli_demo()
        run_cli_sim(args.days)
    else:
        uvicorn.run("src.api:app", host="127.0.0.1", port=args.port, reload=False)


if __name__ == "__main__":
    main()
