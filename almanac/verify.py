import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import zip_longest
from pathlib import Path
from typing import Iterable, Iterator, Optional, Sequence, Set, Tuple

import pandas as pd

# (t, price, size, side, symbol): the fields of farmer's Tick
TickTuple = Tuple[datetime, float, int, str, str]


def farmer_parse_ts(ts: str) -> datetime:
    """Copy of farmer's tickers/csv.py _parse_ts_event: truncate to microseconds."""
    if ts.endswith("Z"):
        ts = ts[:-1]
    if "." in ts:
        base, frac = ts.split(".", 1)
        ts = f"{base}.{(frac + '000000')[:6]}"
    return datetime.fromisoformat(ts).replace(tzinfo=timezone.utc)


def csv_symbols(path: str | Path) -> Set[str]:
    """Symbols with at least one trade in a Databento trades CSV."""
    df = pd.read_csv(path, usecols=["action", "symbol"], dtype="string")
    return set(df.loc[df["action"] == "T", "symbol"].dropna())


def farmer_ticks(path: str | Path, symbols: Sequence[str]) -> Iterator[TickTuple]:
    """
    Trades in file order, parsed the way farmer's CsvTicker parses them, before
    its contract roll logic. If QuestDB returns the same sequence for the same
    symbols, CsvTicker's output (rolls included) is the same from either source.
    """
    wanted = set(symbols)
    with Path(path).open("r", newline="") as f:
        for row in csv.DictReader(f):
            if row["action"] != "T" or row["symbol"] not in wanted:
                continue
            yield (
                farmer_parse_ts(row["ts_event"]),
                float(row["price"]),
                int(float(row["size"])),
                row["side"],
                row["symbol"],
            )


@dataclass
class Comparison:
    expected: int = 0
    actual: int = 0
    # Index and the two rows at the first difference (None past the end of one side)
    first_mismatch: Optional[Tuple[int, Optional[TickTuple], Optional[TickTuple]]] = (
        None
    )

    @property
    def ok(self) -> bool:
        return self.first_mismatch is None and self.expected == self.actual


def compare(expected: Iterable[TickTuple], actual: Iterable[TickTuple]) -> Comparison:
    """Compare two tick streams in order, without holding either in memory."""
    result = Comparison()
    for i, (e, a) in enumerate(zip_longest(expected, actual)):
        if e is not None:
            result.expected += 1
        if a is not None:
            result.actual += 1
        if result.first_mismatch is None and e != a:
            result.first_mismatch = (i, e, a)
    return result
