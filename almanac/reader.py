from datetime import date, datetime, timedelta, timezone
from typing import Iterator, List, Sequence

import psycopg

from .config import QuestDbConfig
from .models import TradeRow
from .schema import SOURCE_DATABENTO


def day_bounds(trade_date: str | date) -> tuple[datetime, datetime]:
    """
    UTC bounds for a backtest date, matching one Databento daily file:
    [YYYY-MM-DD 00:00Z, next day 00:00Z).
    """
    if isinstance(trade_date, str):
        trade_date = datetime.strptime(trade_date, "%Y%m%d").date()

    start = datetime(
        trade_date.year, trade_date.month, trade_date.day, tzinfo=timezone.utc
    )
    return start, start + timedelta(days=1)


class TradeReader:
    """
    Streams trades back out of QuestDB in replay order. Ordering by
    (ts_recv, seq) reproduces Databento file order exactly, and arrival
    order for live ticks.
    """

    def __init__(self, config: QuestDbConfig) -> None:
        self.config = config
        self.conn = psycopg.connect(config.pg_conninfo(), autocommit=True)

    def iter_trades(
        self,
        symbols: Sequence[str],
        start: datetime,
        end: datetime,
        source: str = SOURCE_DATABENTO,
    ) -> Iterator[TradeRow]:
        if not symbols:
            return

        placeholders = ", ".join(["%s"] * len(symbols))
        query = (
            f"SELECT ts, price, size, side, symbol FROM {self.config.table} "
            f"WHERE source = %s AND symbol IN ({placeholders}) "
            f"AND ts >= %s AND ts < %s "
            f"ORDER BY ts_recv, seq"
        )
        params = [source, *symbols, start, end]

        # stream() uses libpq single-row mode, so a full day of ticks never
        # sits in memory at once (QuestDB doesn't support DECLARE CURSOR)
        cur = self.conn.cursor()
        for ts, price, size, side, symbol in cur.stream(query.encode(), params):
            yield TradeRow(
                t=ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts,
                price=price,
                size=size,
                side=side,
                symbol=symbol,
            )

    def iter_day(
        self,
        symbols: Sequence[str],
        trade_date: str | date,
        source: str = SOURCE_DATABENTO,
    ) -> Iterator[TradeRow]:
        start, end = day_bounds(trade_date)
        return self.iter_trades(symbols, start, end, source)

    def available_dates(
        self, source: str = SOURCE_DATABENTO, symbols: Sequence[str] = ()
    ) -> List[date]:
        query = f"SELECT DISTINCT timestamp_floor('d', ts) AS d FROM {self.config.table} WHERE source = %s"
        params: List[object] = [source]
        if symbols:
            query += f" AND symbol IN ({', '.join(['%s'] * len(symbols))})"
            params.extend(symbols)
        query += " ORDER BY d"

        rows = self.conn.execute(query.encode(), params).fetchall()
        return [r[0].date() if isinstance(r[0], datetime) else r[0] for r in rows]

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "TradeReader":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
