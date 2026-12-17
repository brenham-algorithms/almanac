import os
import time as t
from datetime import datetime
from pathlib import Path

import pandas as pd
import psycopg
import pytest

from almanac.config import QuestDbConfig
from almanac.reader import TradeReader
from almanac.schema import ensure_schema
from almanac.sources.databento_csv import read_trades_csv
from almanac.verify import farmer_ticks
from almanac.writer import TradeWriter

pytestmark = pytest.mark.integration

FIXTURE = Path(__file__).parent / "fixtures" / "glbx-mdp3-20251201.trades.csv"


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
    expected = list(farmer_ticks(FIXTURE, symbols))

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


def test_day_is_split_by_receive_time_like_databento_files(config):
    # Executed just before midnight, received just after: Databento puts it in the
    # next day's file, so the reader must too
    rows = [
        ("2026-06-17T23:59:59.5Z", "2026-06-17T23:59:59.6Z", 1.0, 0),
        ("2026-06-17T23:59:59.9Z", "2026-06-18T00:00:00.001Z", 2.0, 0),
        ("2026-06-18T00:00:01.0Z", "2026-06-18T00:00:01.001Z", 3.0, 1),
    ]
    df = pd.DataFrame(
        {
            "ts": pd.to_datetime([r[0] for r in rows], utc=True),
            "ts_recv": pd.to_datetime([r[1] for r in rows], utc=True),
            "source": "databento",
            "symbol": "MNQU6",
            "price": [r[2] for r in rows],
            "size": 1,
            "side": "B",
            "seq": [r[3] for r in rows],
        }
    )
    with TradeWriter(config) as writer:
        writer.write_frame(df)
        writer.flush()
    wait_for_rows(config, 3)

    with TradeReader(config) as reader:
        day1 = [r.price for r in reader.iter_day(["MNQU6"], "20260617")]
        day2 = [r.price for r in reader.iter_day(["MNQU6"], "20260618")]
        dates = reader.available_dates()
        has = [
            reader.has_day(["MNQU6"], d) for d in ("20260616", "20260617", "20260618")
        ]
        has_other_symbol = reader.has_day(["MNQZ6"], "20260618")

    assert day1 == [1.0]
    assert day2 == [2.0, 3.0]
    assert dates == [datetime(2026, 6, 17).date(), datetime(2026, 6, 18).date()]
    assert has == [False, True, True]
    assert not has_other_symbol
