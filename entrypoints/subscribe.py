import argparse
import logging
import signal

from almanac.config import AlmanacConfig
from almanac.schema import ensure_schema
from almanac.sources import RedisSubscriber
from almanac.writer import TradeWriter


def _raise_interrupt(signum, frame):
    # docker stop / systemd send SIGTERM; route it through the same graceful
    # shutdown path as Ctrl-C so buffered ticks are flushed
    raise KeyboardInterrupt


def main(args) -> None:
    logger = logging.getLogger("subscribe")
    logging.basicConfig(level=getattr(logging, args.level.upper(), logging.INFO))

    signal.signal(signal.SIGTERM, _raise_interrupt)

    config = AlmanacConfig.load(args.config)
    ensure_schema(config.questdb)

    with TradeWriter(config.questdb) as writer:
        subscriber = RedisSubscriber(
            logger=logger,
            config=config.redis,
            root_map=config.symbols.root_map,
            writer=writer,
        )
        subscriber.start()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Record distributor ticks from Redis into QuestDB",
    )

    parser.add_argument(
        "--config", type=str, default="config.yaml", help="Config file path"
    )

    parser.add_argument(
        "--level",
        type=str,
        default="INFO",
        help="Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)",
    )

    args = parser.parse_args()
    main(args)
