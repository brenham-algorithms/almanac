from datetime import date, datetime, timedelta, timezone
from typing import Iterator, List, Sequence

import psycopg

from .config import QuestDbConfig
from .models import TradeRow
from .schema import SOURCE_DATABENTO

# Days are selected by ts_recv, but ts is the designated timestamp, so queries also
# bound ts for partition pruning. A trade's ts and ts_recv are within this of each
# other (microseconds for Databento; ProjectX re-sends after the daily break arrive
# up to about 35 minutes late).
RECV_MARGIN = timedelta(hours=1)

# Rows fetched per network round trip when streaming. Row-at-a-time streaming
# was 2-3x slower than reading the Databento CSVs; 10k-row chunks are 3-4x faster.
# Chunked mode needs libpq 17+, which the psycopg[binary] wheel bundles.
STREAM_CHUNK = 10_000


def day_bounds(trade_date: str | date) -> tuple[datetime, datetime]:
    """
    UTC bounds for a backtest date: [YYYY-MM-DD 00:00Z, next day 00:00Z) in
    ts_recv, the same split as Databento's daily files.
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
    order for live ticks. Time ranges select on ts_recv, so a day holds the
    same trades as its Databento file, including trades executed just before
    midnight and received just after.
    """

    def __init__(self, config: QuestDbConfig) -> None:
        self.config = config
        self.conn = psycopg.connect(config.pg_conninfo(), autocommit=True)

    def _where(
        self, symbols: Sequence[str], start: datetime, end: datetime, source: str
    ) -> tuple[str, List[object]]:
        placeholders = ", ".join(["%s"] * len(symbols))
        clause = (
            f"WHERE source = %s AND symbol IN ({placeholders}) "
            f"AND ts >= %s AND ts < %s AND ts_recv >= %s AND ts_recv < %s"
        )
        params: List[object] = [
            source,
            *symbols,
            start - RECV_MARGIN,
            end + RECV_MARGIN,
            start,
            end,
        ]
        return clause, params

    def iter_trades(
        self,
        symbols: Sequence[str],
        start: datetime,
        end: datetime,
        source: str = SOURCE_DATABENTO,
    ) -> Iterator[TradeRow]:
        if not symbols:
            return

        where, params = self._where(symbols, start, end, source)
        query = (
            f"SELECT ts, price, size, side, symbol FROM {self.config.table} "
            f"{where} ORDER BY ts_recv, seq"
        )

        # stream() fetches STREAM_CHUNK rows at a time, so a full day of ticks
        # never sits in memory at once (QuestDB doesn't support DECLARE CURSOR)
        cur = self.conn.cursor()
        rows = cur.stream(query.encode(), params, size=STREAM_CHUNK)
        for ts, price, size, side, symbol in rows:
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

    def has_day(
        self,
        symbols: Sequence[str],
        trade_date: str | date,
        source: str = SOURCE_DATABENTO,
    ) -> bool:
        """Whether iter_day would return any trades, without reading them."""
        if not symbols:
            return False

        where, params = self._where(symbols, *day_bounds(trade_date), source)
        query = f"SELECT ts FROM {self.config.table} {where} LIMIT 1"
        return self.conn.execute(query.encode(), params).fetchone() is not None

    def available_dates(
        self, source: str = SOURCE_DATABENTO, symbols: Sequence[str] = ()
    ) -> List[date]:
        query = f"SELECT DISTINCT timestamp_floor('d', ts_recv) AS d FROM {self.config.table} WHERE source = %s"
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
