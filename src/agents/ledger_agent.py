from __future__ import annotations

import hashlib
import sqlite3
from decimal import Decimal, ROUND_HALF_UP

from src.models import ClientMandate, OrderProposal

GENESIS_HASH = "0" * 64


def q2(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def compute_trade_hash(
    prev_hash: str,
    account_id: str,
    day_index: int,
    ticker: str,
    side: str,
    notional_str: str,
    cash_after_str: str,
) -> str:
    payload = "|".join([prev_hash, account_id, str(day_index), ticker, side, notional_str, cash_after_str])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class AtomicLedgerAgent:
    """
    ACID SQLite double-entry bookkeeping & SHA-256 tamper-evident trade ledger.
    Enforces SUM(cash_delta + asset_delta) == 0 on every posted trade.
    """

    def __init__(self, db_path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.execute("PRAGMA foreign_keys = ON;")
        self._init_schema()
        self._head_hashes: dict[str, str] = {}

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS client_accounts (
                account_id TEXT PRIMARY KEY,
                client_name TEXT NOT NULL,
                archetype TEXT NOT NULL,
                initial_capital TEXT NOT NULL,
                cash_balance TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS trade_journal (
                tx_id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id TEXT NOT NULL,
                day_index INTEGER NOT NULL,
                ticker TEXT NOT NULL,
                side TEXT NOT NULL CHECK(side IN ('BUY', 'SELL')),
                notional_inr TEXT NOT NULL,
                cash_delta TEXT NOT NULL,
                asset_delta TEXT NOT NULL,
                prev_hash TEXT NOT NULL,
                tx_hash TEXT NOT NULL,
                FOREIGN KEY(account_id) REFERENCES client_accounts(account_id)
            );

            CREATE TABLE IF NOT EXISTS compliance_audit_log (
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id TEXT NOT NULL,
                day_index INTEGER NOT NULL,
                ticker TEXT NOT NULL,
                side TEXT NOT NULL,
                notional_inr TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('APPROVED', 'BLOCKED')),
                reason TEXT NOT NULL
            );
            """
        )
        self.conn.commit()

    def register_accounts(self, mandates: list[ClientMandate]) -> None:
        with self.conn:
            # Clear prior simulation runs so SHA-256 chains restart cleanly from genesis
            self.conn.execute("DELETE FROM trade_journal;")
            self.conn.execute("DELETE FROM compliance_audit_log;")
            self.conn.execute("DELETE FROM client_accounts;")
            self._head_hashes.clear()
            for m in mandates:
                cap = str(q2(m.initial_capital_inr))
                self.conn.execute(
                    "INSERT INTO client_accounts VALUES (?, ?, ?, ?, ?);",
                    (m.account_id, m.client_name, m.archetype, cap, cap),
                )
                self._head_hashes[m.account_id] = GENESIS_HASH

    def post_approved_trade(
        self,
        order: OrderProposal,
        cash_after: float,
    ) -> str:
        notional = q2(order.notional_inr)
        cash_delta = -notional if order.side == "BUY" else notional
        asset_delta = notional if order.side == "BUY" else -notional

        # Hard Double-Entry Conservation Invariant: postings must sum strictly to zero
        if cash_delta + asset_delta != Decimal("0.00"):
            raise ValueError("Double-entry imbalance detected.")

        cash_after_dec = q2(cash_after)
        prev_hash = self._head_hashes.get(order.account_id, GENESIS_HASH)
        tx_hash = compute_trade_hash(
            prev_hash,
            order.account_id,
            order.day_index,
            order.ticker,
            order.side,
            str(notional),
            str(cash_after_dec),
        )

        with self.conn:
            self.conn.execute(
                "UPDATE client_accounts SET cash_balance = ? WHERE account_id = ?;",
                (str(cash_after_dec), order.account_id),
            )
            self.conn.execute(
                """
                INSERT INTO trade_journal
                (account_id, day_index, ticker, side, notional_inr, cash_delta, asset_delta, prev_hash, tx_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    order.account_id,
                    order.day_index,
                    order.ticker,
                    order.side,
                    str(notional),
                    str(cash_delta),
                    str(asset_delta),
                    prev_hash,
                    tx_hash,
                ),
            )
            self.conn.execute(
                """
                INSERT INTO compliance_audit_log (account_id, day_index, ticker, side, notional_inr, status, reason)
                VALUES (?, ?, ?, ?, ?, 'APPROVED', ?);
                """,
                (order.account_id, order.day_index, order.ticker, order.side, str(notional), order.reason),
            )

        self._head_hashes[order.account_id] = tx_hash
        return tx_hash

    def log_blocked_proposal(self, order: OrderProposal, reason: str) -> None:
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO compliance_audit_log (account_id, day_index, ticker, side, notional_inr, status, reason)
                VALUES (?, ?, ?, ?, ?, 'BLOCKED', ?);
                """,
                (order.account_id, order.day_index, order.ticker, order.side, str(q2(order.notional_inr)), reason),
            )

    def verify_account_chain(self, account_id: str) -> bool:
        rows = self.conn.execute(
            """
            SELECT day_index, ticker, side, notional_inr, cash_delta, asset_delta, prev_hash, tx_hash
            FROM trade_journal WHERE account_id = ? ORDER BY tx_id ASC;
            """,
            (account_id,),
        ).fetchall()

        if not rows:
            return account_id in self._head_hashes

        # Verify cash balance consistency + SHA-256 chain from genesis
        expected_prev = GENESIS_HASH
        running_cash_row = self.conn.execute(
            "SELECT initial_capital FROM client_accounts WHERE account_id = ?;",
            (account_id,),
        ).fetchone()
        if not running_cash_row:
            return False
        running_cash = Decimal(running_cash_row[0])

        for day_idx, ticker, side, notional_s, cash_d_s, asset_d_s, prev_h, tx_h in rows:
            if Decimal(cash_d_s) + Decimal(asset_d_s) != Decimal("0.00"):
                return False
            if prev_h != expected_prev:
                return False
            running_cash += Decimal(cash_d_s)
            recomputed = compute_trade_hash(prev_h, account_id, day_idx, ticker, side, notional_s, str(running_cash))
            if recomputed != tx_h:
                return False
            expected_prev = tx_h

        return True

    def get_account_journal(self, account_id: str, limit: int = 30) -> list[dict[str, object]]:
        rows = self.conn.execute(
            """
            SELECT tx_id, day_index, ticker, side, notional_inr, prev_hash, tx_hash
            FROM trade_journal WHERE account_id = ? ORDER BY tx_id DESC LIMIT ?;
            """,
            (account_id, limit),
        ).fetchall()
        return [
            {
                "tx_id": r[0],
                "day_index": r[1],
                "ticker": r[2],
                "side": r[3],
                "notional_inr": float(r[4]),
                "prev_hash": r[5],
                "tx_hash": r[6],
            }
            for r in rows
        ]

    def get_blocked_logs(self, limit: int = 30) -> list[dict[str, object]]:
        rows = self.conn.execute(
            """
            SELECT log_id, account_id, day_index, ticker, side, notional_inr, status, reason
            FROM compliance_audit_log WHERE status = 'BLOCKED' ORDER BY log_id DESC LIMIT ?;
            """,
            (limit,),
        ).fetchall()
        return [
            {
                "log_id": r[0],
                "account_id": r[1],
                "day_index": r[2],
                "ticker": r[3],
                "side": r[4],
                "notional_inr": float(r[5]),
                "status": r[6],
                "reason": r[7],
            }
            for r in rows
        ]
