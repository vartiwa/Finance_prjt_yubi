from __future__ import annotations

import hmac
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from src.models import ClientMandate, OrderProposal
from src.simulation.runner import AutonomousPortfolioSystem

STATIC_HTML_PATH = Path(__file__).resolve().parent / "static" / "index.html"


class SimulateRequest(BaseModel):
    trading_days: int = Field(default=504, ge=30, le=1260)
    seed: int = Field(default=20261206)


def _verify_api_key(configured_key: str | None, x_api_key: str | None, authorization: str | None) -> bool:
    if not configured_key:
        return True
    candidate = x_api_key
    if not candidate and authorization and authorization.lower().startswith("bearer "):
        candidate = authorization[7:].strip()
    if not candidate:
        return False
    return hmac.compare_digest(candidate, configured_key)


def create_app(auto_simulate: bool = True, api_key: str | None = None) -> FastAPI:
    app = FastAPI(title="AegisPM — Autonomous Portfolio Management System", version="1.0.0")
    pms = AutonomousPortfolioSystem(seed=20261206, db_path=":memory:")
    expected_key = api_key if api_key is not None else (os.getenv("AEGIS_API_KEY") or None)

    if auto_simulate:
        pms.run_horizon(trading_days=504, inject_rogue_attempts=True)
    app.state.pms = pms

    @app.middleware("http")
    async def security_middleware(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        if expected_key and request.url.path.startswith("/v1/"):
            ok = _verify_api_key(
                expected_key,
                request.headers.get("x-api-key"),
                request.headers.get("authorization"),
            )
            if not ok:
                return JSONResponse({"detail": "Unauthorized: invalid or missing API key."}, status_code=401)

        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/v1/"):
            response.headers["Cache-Control"] = "no-store"
        if request.url.path == "/":
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'"
            )
        return response

    @app.get("/", response_class=HTMLResponse)
    def dashboard() -> HTMLResponse:
        return HTMLResponse(content=STATIC_HTML_PATH.read_text(encoding="utf-8"))

    @app.get("/health")
    def health() -> dict[str, object]:
        summary = pms.last_summary
        return {
            "status": "ok",
            "auth_enabled": bool(expected_key),
            "accounts": summary.total_accounts if summary else 0,
            "compliance_breaches": summary.total_compliance_breaches if summary else 0,
            "all_hash_chains_intact": summary.all_hash_chains_intact if summary else True,
        }

    @app.get("/v1/summary")
    def get_summary() -> dict[str, object]:
        if pms.last_summary is None:
            pms.run_horizon(trading_days=504, inject_rogue_attempts=True)
        assert pms.last_summary is not None
        return {
            **pms.last_summary.model_dump(),
            "universe": {k: v.model_dump() for k, v in pms.universe.items()},
            "sample_nav_series": pms.states["ACC-101"].nav_history[::12],
            "regimes": {
                "expansion_days": "0-169",
                "rate_hike_shock_days": "170-269",
                "recovery_days": "270-503",
            },
        }

    @app.post("/v1/simulate")
    def rerun_simulation(req: SimulateRequest) -> dict[str, object]:
        pms.market_agent.seed = req.seed
        summary = pms.run_horizon(trading_days=req.trading_days, inject_rogue_attempts=True)
        return summary.model_dump()

    @app.get("/v1/accounts/{account_id}")
    def get_account_detail(account_id: str) -> dict[str, object]:
        if account_id not in pms.states:
            raise HTTPException(status_code=404, detail="Account not found")
        st = pms.states[account_id]
        latest_prices = pms.market_timeline[-1].prices
        total_nav = st.cash_inr + sum(q * latest_prices[t] for t, q in st.holdings.items())
        allocations = {
            t: round(((st.holdings.get(t, 0.0) * latest_prices[t]) / total_nav) * 100, 2) if total_nav > 0 else 0.0
            for t in pms.universe
        }
        allocations["CASH"] = round((st.cash_inr / total_nav) * 100, 2) if total_nav > 0 else 100.0
        return {
            "mandate": st.mandate.model_dump(),
            "cash_inr": round(st.cash_inr, 2),
            "nav_inr": round(total_nav, 2),
            "allocations_pct": allocations,
            "nav_series": st.nav_history[::10],
            "chain_intact": pms.ledger.verify_account_chain(account_id),
            "journal": pms.ledger.get_account_journal(account_id, limit=25),
        }

    @app.put("/v1/mandates/{account_id}")
    def update_account_mandate(account_id: str, mandate: ClientMandate) -> dict[str, object]:
        if account_id not in pms.states:
            raise HTTPException(status_code=404, detail="Account not found")
        pms.states[account_id].mandate = mandate
        for idx, m in enumerate(pms.mandates):
            if m.account_id == account_id:
                pms.mandates[idx] = mandate
        return {"status": "updated", "mandate": mandate.model_dump()}

    @app.post("/v1/orders/test")
    def test_order(order: OrderProposal) -> dict[str, object]:
        if order.account_id not in pms.states:
            raise HTTPException(status_code=404, detail="Account not found")
        decision, prices = pms.test_manual_order(order)
        return {
            "decision": decision.model_dump(),
            "asset_price": prices.get(order.ticker),
            "chain_intact": pms.ledger.verify_account_chain(order.account_id),
        }

    @app.get("/v1/audit/blocked")
    def get_blocked_audit() -> dict[str, object]:
        return {"blocked_proposals": pms.ledger.get_blocked_logs(limit=40)}

    return app


app = create_app(auto_simulate=True)
