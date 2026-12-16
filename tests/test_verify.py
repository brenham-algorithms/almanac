from datetime import datetime, timezone
from pathlib import Path

from almanac.sources.databento_csv import read_trades_csv
from almanac.verify import compare, csv_symbols, farmer_parse_ts, farmer_ticks

FIXTURE = Path(__file__).parent / "fixtures" / "glbx-mdp3-20251201.trades.csv"


def test_farmer_parse_ts_truncates_to_microseconds():
    assert farmer_parse_ts("2025-12-01T00:00:00.123456789Z") == datetime(
        2025, 12, 1, 0, 0, 0, 123456, tzinfo=timezone.utc
    )


def test_import_rows_match_farmer_parsing():
    # The pandas import path and farmer's csv parsing agree on every trade
    symbols = sorted(csv_symbols(FIXTURE))
    imported = [
        (r.ts.to_pydatetime(), r.price, r.size, r.side, r.symbol)
        for df in read_trades_csv(FIXTURE)
        for r in df.itertuples()
    ]
    result = compare(farmer_ticks(FIXTURE, symbols), imported)
    assert result.ok and result.expected > 0


def test_compare_reports_the_first_difference_and_both_counts():
    t = datetime(2025, 12, 1, tzinfo=timezone.utc)
    a = (t, 1.0, 1, "B", "X")
    b = (t, 2.0, 1, "B", "X")
    assert compare([a, a], [a, a]).ok

    result = compare([a, a, a], [a, b])
    assert not result.ok
    assert (result.expected, result.actual) == (3, 2)
    assert result.first_mismatch == (1, a, b)

    result = compare([a], [a, a])
    assert not result.ok and result.first_mismatch == (1, None, a)
