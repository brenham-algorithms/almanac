import json
import logging
import time as t
from datetime import datetime, timezone
from typing import Any, Dict, Mapping, Optional

import redis

from ..config import RedisConfig
from ..schema import SOURCE_PROJECTX
from ..symbols import projectx_to_cme
from ..writer import TradeWriter

# Flush buffered rows at least this often; the ILP client only checks its
# own auto-flush interval when a new row arrives, so a quiet market would
# otherwise leave rows sitting in the buffer
FLUSH_INTERVAL_SECONDS = 1.0
POLL_TIMEOUT_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 30.0


def parse_message(
    data: bytes | str,
    root_map: Mapping[str, str],
    recv_time: datetime,
    seq: int,
) -> Optional[Dict[str, Any]]:
    """
    Convert a distributor tick payload into a trades table row. Returns None
    for non-standard trades (type > 1), which farmer's RedisTicker also skips.
    """
    trade = json.loads(data)

    if trade["type"] > 1:
        return None

    return {
        "ts": datetime.fromisoformat(trade["timestamp"]).astimezone(timezone.utc),
        "ts_recv": recv_time,
        "source": SOURCE_PROJECTX,
        "symbol": projectx_to_cme(trade["contractId"], root_map),
        "contract_id": trade["contractId"],
        "price": float(trade["price"]),
        "size": int(trade["volume"]),
        "side": "B" if trade["type"] == 0 else "A",
        "seq": seq,
    }


class RedisSubscriber:
    """
    Pattern-subscribes to distributor tick channels and writes every tick to
    QuestDB. Reconnects with backoff when Redis goes away and logs the gap,
    since pub/sub has no replay.
    """

    def __init__(
        self,
        logger: logging.Logger,
        config: RedisConfig,
        root_map: Mapping[str, str],
        writer: TradeWriter,
    ) -> None:
        self.logger = logger
        self.config = config
        self.root_map = root_map
        self.writer = writer

        # Seeded from wall-clock ns so keys stay unique across restarts
        self.seq = t.time_ns()
        self.pending = 0
        self.last_flush = t.monotonic()
        self.counts: Dict[str, int] = {}

    def start(self) -> None:
        backoff = 1.0
        gap_start: Optional[datetime] = None

        try:
            while True:
                client = redis.Redis(
                    host=self.config.host,
                    port=self.config.port,
                    db=0,
                    health_check_interval=30,
                    socket_keepalive=True,
                )
                pubsub = client.pubsub(ignore_subscribe_messages=True)
                try:
                    pubsub.psubscribe(self.config.channel_pattern)
                    self.logger.info(
                        f"subscribed to Redis pattern {self.config.channel_pattern}"
                    )
                    if gap_start is not None:
                        self.logger.warning(
                            f"data gap: no ticks recorded from {gap_start.isoformat()} "
                            f"to {datetime.now(timezone.utc).isoformat()}"
                        )
                        gap_start = None
                    backoff = 1.0

                    self._listen(pubsub)
                except (redis.ConnectionError, redis.TimeoutError) as e:
                    if gap_start is None:
                        gap_start = datetime.now(timezone.utc)
                    self.logger.error(
                        f"Redis connection lost ({e}), reconnecting in {backoff:.0f}s"
                    )
                    self._safe_flush()
                    t.sleep(backoff)
                    backoff = min(backoff * 2, MAX_BACKOFF_SECONDS)
                finally:
                    try:
                        pubsub.close()
                        client.close()
                    except Exception:
                        pass
        except KeyboardInterrupt:
            self.logger.info(f"shutting down; ticks written per symbol: {self.counts}")
            self._safe_flush()

    def _listen(self, pubsub: Any) -> None:
        while True:
            message = pubsub.get_message(timeout=POLL_TIMEOUT_SECONDS)
            if message is not None and message["type"] == "pmessage":
                self._handle(message["data"])

            if (
                self.pending
                and t.monotonic() - self.last_flush >= FLUSH_INTERVAL_SECONDS
            ):
                self._safe_flush()

    def _handle(self, data: bytes) -> None:
        # One bad message must never kill the loop
        try:
            row = parse_message(
                data, self.root_map, datetime.now(timezone.utc), self.seq
            )
            if row is None:
                return

            self.seq += 1
            self.writer.write_trade(row)
            self.pending += 1
            self.counts[row["symbol"]] = self.counts.get(row["symbol"], 0) + 1
        except Exception:
            self.logger.exception(f"failed to handle tick message: {data!r}")

    def _safe_flush(self) -> None:
        try:
            self.writer.flush()
            self.logger.debug(f"flushed {self.pending} ticks")
        except Exception:
            self.logger.exception(f"failed to flush {self.pending} ticks to QuestDB")
        self.pending = 0
        self.last_flush = t.monotonic()
