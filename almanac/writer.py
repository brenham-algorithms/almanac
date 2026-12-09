from types import TracebackType
from typing import Any, Dict, Optional, Type

import pandas as pd
from questdb import Sender

from .config import QuestDbConfig

SYMBOL_COLUMNS = ["source", "symbol", "contract_id", "side"]


class TradeWriter:
    """
    Thin wrapper around the QuestDB ILP/HTTP sender that knows the trades
    table layout. Rows are buffered and flushed every auto_flush_rows rows or
    auto_flush_interval_ms, whichever comes first.
    """

    def __init__(
        self,
        config: QuestDbConfig,
        auto_flush_rows: int = 1000,
        auto_flush_interval_ms: int = 1000,
    ) -> None:
        self.table = config.table
        self.sender = Sender.from_conf(
            config.ilp_conf(
                auto_flush_rows=auto_flush_rows,
                auto_flush_interval=auto_flush_interval_ms,
            )
        )
        self.sender.establish()

    def write_trade(self, row: Dict[str, Any]) -> None:
        symbols = {k: row[k] for k in SYMBOL_COLUMNS if row.get(k) is not None}
        columns = {
            k: v
            for k, v in row.items()
            if k not in SYMBOL_COLUMNS and k != "ts" and v is not None
        }
        self.sender.row(self.table, symbols=symbols, columns=columns, at=row["ts"])

    def write_frame(self, df: pd.DataFrame) -> None:
        symbols = [c for c in SYMBOL_COLUMNS if c in df.columns]
        self.sender.dataframe(df, table_name=self.table, symbols=symbols, at="ts")

    def flush(self) -> None:
        self.sender.flush()

    def close(self) -> None:
        self.sender.close()

    def __enter__(self) -> "TradeWriter":
        return self

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()
