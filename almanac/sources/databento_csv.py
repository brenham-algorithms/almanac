import re
from pathlib import Path
from typing import Iterable, Iterator, List, Optional, Sequence

import pandas as pd

from ..schema import SOURCE_DATABENTO

# Same naming as farmer's CsvTicker / CsvAggregator
FNAME_PREFIX = "glbx-mdp3-"
FNAME_POSTFIX = ".trades.csv"
FNAME_RE = re.compile(rf"{re.escape(FNAME_PREFIX)}(\d{{8}}){re.escape(FNAME_POSTFIX)}$")

CSV_DTYPES = {
    "action": "string",
    "side": "string",
    "symbol": "string",
    "instrument_id": "int64",
    "price": "float64",
    "size": "int64",
    "flags": "int32",
    "sequence": "int64",
}
CSV_COLUMNS = ["ts_recv", "ts_event", *CSV_DTYPES]


def find_trade_files(paths: Iterable[str | Path]) -> List[Path]:
    """
    Expand files and directories into a sorted list of Databento daily
    trades files.
    """
    files: List[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files.extend(
                f
                for f in p.glob(f"{FNAME_PREFIX}*{FNAME_POSTFIX}")
                if FNAME_RE.search(f.name)
            )
        elif p.is_file():
            files.append(p)
        else:
            raise FileNotFoundError(p)

    return sorted(set(files))


def _parse_ts(col: pd.Series) -> pd.Series:
    # Truncate to microseconds, matching farmer's _parse_ts_event
    return pd.to_datetime(col, utc=True, format="ISO8601").dt.floor("us")


def read_trades_csv(
    path: str | Path,
    symbols: Optional[Sequence[str]] = None,
    chunksize: int = 500_000,
) -> Iterator[pd.DataFrame]:
    """
    Read a Databento GLBX MDP3 trades CSV and yield DataFrames shaped like the
    trades table. seq is the 0-based data row number in the file, assigned
    before any filtering so it is stable across imports with different
    symbol filters.
    """
    offset = 0
    reader = pd.read_csv(
        path,
        usecols=CSV_COLUMNS,
        dtype=CSV_DTYPES,
        chunksize=chunksize,
    )
    for chunk in reader:
        chunk.index = pd.RangeIndex(offset, offset + len(chunk))
        offset += len(chunk)

        mask = chunk["action"] == "T"
        if symbols is not None:
            mask &= chunk["symbol"].isin(symbols)
        chunk = chunk[mask]
        if chunk.empty:
            continue

        yield pd.DataFrame(
            {
                "ts": _parse_ts(chunk["ts_event"]),
                "ts_recv": _parse_ts(chunk["ts_recv"]),
                "source": SOURCE_DATABENTO,
                "symbol": chunk["symbol"],
                "instrument_id": chunk["instrument_id"],
                "price": chunk["price"],
                "size": chunk["size"],
                "side": chunk["side"],
                "flags": chunk["flags"],
                "exch_seq": chunk["sequence"],
                "seq": chunk.index.to_series().astype("int64"),
            }
        ).reset_index(drop=True)
