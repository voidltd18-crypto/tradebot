import ast
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path


def test_only_changed_evidence_can_renew_an_expired_cooldown(tmp_path):
    database = tmp_path / "cooldowns.db"

    def connect():
        return sqlite3.connect(database)

    with connect() as conn:
        conn.execute("""
            CREATE TABLE symbol_reputation_cooldowns (
                symbol TEXT PRIMARY KEY, started_at TEXT, expires_at TEXT,
                score REAL, reason TEXT, active INTEGER, updated_at TEXT
            )
        """)

    source = Path(__file__).resolve().parents[1] / "backend/legacy/monolith.py"
    module = ast.parse(source.read_text(encoding="utf-8"))
    fn = next(node for node in module.body if isinstance(node, ast.FunctionDef)
              and node.name == "_symbol_reputation_set_cooldown")
    scope = dict(SQLITE_ENABLED=True, _symbol_reputation_ensure_table=lambda: None,
                 datetime=datetime, UTC=UTC, timedelta=timedelta,
                 SYMBOL_REPUTATION_COOLDOWN_DAYS=3, db_connect=connect)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(source), "exec"), scope)
    set_cooldown = scope[fn.name]

    def stored():
        with connect() as conn:
            return conn.execute("SELECT score, active, expires_at FROM symbol_reputation_cooldowns").fetchone()

    set_cooldown("AAPL", 20, "first sample")
    original = stored()
    assert original[:2] == (20, 1)
    set_cooldown("AAPL", 19, "changed while active")
    assert stored() == original
    with connect() as conn:
        conn.execute("UPDATE symbol_reputation_cooldowns SET active=0")
    set_cooldown("AAPL", 20, "first sample")
    assert stored() == (20, 0, original[2])
    set_cooldown("AAPL", 19, "changed after expiry")
    assert stored()[:2] == (19, 1)
