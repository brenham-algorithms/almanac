from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from almanac.sources.databento_csv import find_trade_files, read_trades_csv

FIXTURES = Path(__file__).parent / "fixtures"
FIXTURE = FIXTURES / "glbx-mdp3-20251201.trades.csv"


def _read(**kwargs) -> pd.DataFrame:
    return pd.concat(list(read_trades_csv(FIXTURE, **kwargs)), ignore_index=True)


def test_find_trade_files():
    assert find_trade_files([FIXTURES]) == [FIXTURE]


def test_shape_and_first_row():
    df = _read()
    assert len(df) == 50
    first = df.iloc[0]
    assert first["ts"] == datetime(2025, 12, 1, 0, 0, 1, 120611, tzinfo=timezone.utc)
    assert first["ts_recv"] == datetime(
        2025, 12, 1, 0, 0, 1, 121153, tzinfo=timezone.utc
    )
    assert first["source"] == "databento"
    assert first["symbol"] == "CLF6"
    assert first["price"] == 59.39
    assert first["size"] == 13
    assert first["side"] == "A"
    assert first["exch_seq"] == 1205443
    assert first["seq"] == 0


def test_exact_duplicate_rows_get_distinct_seq():
    df = _read()
    # Rows 1 and 2 of the fixture are identical fills
    assert df.iloc[1].drop("seq").equals(df.iloc[2].drop("seq"))
    assert list(df["seq"][:3]) == [0, 1, 2]


def test_seq_is_stable_across_chunks_and_filters():
    full = _read()
    chunked = _read(chunksize=7)
    pd.testing.assert_frame_equal(full, chunked)

    filtered = _read(symbols=["CLG6"])
    assert set(filtered["symbol"]) == {"CLG6"}
    expected = full[full["symbol"] == "CLG6"].reset_index(drop=True)
    pd.testing.assert_frame_equal(filtered, expected)
