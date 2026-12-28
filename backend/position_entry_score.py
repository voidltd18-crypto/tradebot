"""Display-only entry evidence; never changes stock admission or ownership.

Scores belong to a specific bot purchase intent, not a ticker's latest scan.
Legacy receipts can be recovered from the production order submission
logs (AUTO V16 PORTFOLIO and V21 ADAPTIVE BUY SUBMITTED).
They are only matched to a broker-verified, current bot intent with the same
symbol, reserved amount, and reservation immediately preceding its receipt.
"""
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import math
import sqlite3
import os
import json

# Original rounded order-log receipts can be supplied privately in the service
# environment; never commit account-specific trades to the public repository.
def _legacy_receipts():
    try:
        rows = json.loads(os.getenv("TRADEBOT_ENTRY_SCORE_RECOVERY_JSON", "[]"))
        if not isinstance(rows, list) or len(rows) > 100:
            return []
        return [tuple(row) for row in rows if isinstance(row, list) and len(row) == 5]
    except (TypeError, ValueError):
        return []


MAX_EVIDENCE_AGE_SECONDS = 360


def init_entry_score_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS stock_entry_scores (
        client_order_id TEXT PRIMARY KEY, symbol TEXT NOT NULL,
        portfolio_score REAL NOT NULL, confidence REAL NOT NULL,
        recorded_at TEXT NOT NULL
    )""")


def _unit(value):
    if isinstance(value, bool):
        raise ValueError("Invalid score")
    value = float(value)
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("Invalid score")
    return value


def record_entry_score(db_path, client_id, symbol, score, confidence):
    """Best effort after broker acknowledgement; a busy DB must not block trading."""
    if not client_id or not symbol:
        raise ValueError("Missing order identity")
    with closing(sqlite3.connect(db_path, timeout=.25)) as conn, conn:
        conn.execute("INSERT OR IGNORE INTO stock_entry_scores VALUES (?,?,?,?,?)",
                     (client_id, symbol, _unit(score), _unit(confidence),
                      datetime.now(timezone.utc).isoformat()))


def read_verified_entry_score(connect, symbol, client_id):
    """Caller must have verified exclusive current broker inventory for client_id."""
    with closing(connect()) as conn:
        intent = conn.execute(
            "SELECT notional, created_at FROM stock_ownership_intents WHERE symbol=? AND client_order_id=?",
            (symbol, client_id)).fetchone()
        if not intent:
            return None
        row = conn.execute(
            "SELECT portfolio_score,confidence FROM stock_entry_scores WHERE symbol=? AND client_order_id=?",
            (symbol, client_id)).fetchone()
        if row:
            return {"portfolioScore": _unit(row[0]), "confidence": _unit(row[1]), "source": "recorded_entry"}
        amount, created_at = intent
        created = datetime.fromisoformat(created_at)
        if created.tzinfo is None:
            return None
        matches = [(score, confidence) for ticker, notional, stamp, score, confidence in _legacy_receipts()
                   if ticker == symbol and Decimal(amount) == Decimal(notional)
                   and 0 <= (datetime.fromisoformat(stamp.replace("Z", "+00:00")) - created).total_seconds() <= 120]
        if len(matches) == 1:
            score, confidence = matches[0]
            return {"portfolioScore": _unit(score), "confidence": _unit(confidence), "source": "recovered_order_log"}
    return None


def with_entry_scores(snapshot, cache, now):
    """Attach only matching, recently verified metadata to the authenticated response.
    No database or broker calls on the fast dashboard path.
    """
    if not snapshot or not snapshot.get("ok"):
        return snapshot
    details = snapshot.get("positionDetails")
    if not isinstance(details, list):
        return snapshot
    output = []
    for position in details:
        p = dict(position)
        evidence = cache.get(p.get("symbol"))
        if (p.get("assetClass") == "us_equity" and evidence
                and p.get("qty") == evidence.get("qty") and p.get("entry") == evidence.get("entry")
                and 0 <= now - evidence["verifiedMonotonic"] <= MAX_EVIDENCE_AGE_SECONDS):
            p["entryScore"] = evidence["score"]
        output.append(p)
    return {**snapshot, "positionDetails": output}
