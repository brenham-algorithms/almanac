import csv
import os
import time as t
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Sequence, Tuple

import psycopg
import pytest

from almanac.config import QuestDbConfig
from almanac.reader import TradeReader
from almanac.schema import ensure_schema
from almanac.sources.databento_csv import read_trades_csv
from almanac.writer import TradeWriter

pytestmark = pytest.mark.integration

FIXTURE = Path(__file__).parent / "fixtures" / "glbx-mdp3-20251201.trades.csv"


def _farmer_parse_ts(ts: str) -> datetime:
    # Copy of farmer's tickers/csv.py _parse_ts_event
    if ts.endswith("Z"):
        ts = ts[:-1]
    if "." in ts:
        base, frac = ts.split(".", 1)
        ts = f"{base}.{(frac + '000000')[:6]}"
    return datetime.fromisoformat(ts).replace(tzinfo=timezone.utc)


def farmer_rows(path: Path, symbols: Sequence[str]) -> List[Tuple]:
    """Ticks as farmer's CsvTicker sees them, minus contract roll logic."""
    out = []
    with path.open("r", newline="") as f:
        for row in csv.DictReader(f):
            if row["action"] != "T" or row["symbol"] not in symbols:
                continue
            out.append(
                (
                    _farmer_parse_ts(row["ts_event"]),
                    float(row["price"]),
                    int(float(row["size"])),
                    row["side"],
                    row["symbol"],
                )
            )
    return out


def wait_for_rows(config: QuestDbConfig, expected: int) -> None:
    # WAL tables apply writes asynchronously
    with psycopg.connect(config.pg_conninfo(), autocommit=True) as conn:
        for _ in range(100):
            row = conn.execute(
                f"SELECT count() FROM {config.table}".encode()
            ).fetchone()
            if row and row[0] == expected:
                return
            t.sleep(0.1)
    raise AssertionError(f"expected {expected} rows in {config.table}")


@pytest.fixture
def config():
    config = QuestDbConfig(table=f"trades_test_{os.getpid()}")
    ensure_schema(config)
    yield config
    with psycopg.connect(config.pg_conninfo(), autocommit=True) as conn:
        conn.execute(f"DROP TABLE IF EXISTS {config.table}".encode())


def _import(config: QuestDbConfig) -> None:
    with TradeWriter(config) as writer:
        for df in read_trades_csv(FIXTURE):
            writer.write_frame(df)
        writer.flush()


def test_csv_parity_and_idempotent_reimport(config):
    symbols = ["CLF6", "CLG6", "CLH6"]
    expected = farmer_rows(FIXTURE, symbols)

    _import(config)
    wait_for_rows(config, 50)
    _import(config)
    t.sleep(1)
    wait_for_rows(config, 50)

    with TradeReader(config) as reader:
        actual = [
            (r.t, r.price, r.size, r.side, r.symbol)
            for r in reader.iter_day(symbols, "20251201")
        ]
        assert reader.available_dates() == [datetime(2025, 12, 1).date()]

    assert actual == expected
