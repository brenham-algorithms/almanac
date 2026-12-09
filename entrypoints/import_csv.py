import argparse
import logging
import time as t

from almanac.config import AlmanacConfig
from almanac.schema import ensure_schema
from almanac.sources import find_trade_files, read_trades_csv
from almanac.writer import TradeWriter


def main(args) -> None:
    logger = logging.getLogger("import_csv")
    logging.basicConfig(level=getattr(logging, args.level.upper(), logging.INFO))

    config = AlmanacConfig.load(args.config)
    ensure_schema(config.questdb)

    files = find_trade_files(args.paths)
    if not files:
        logger.warning("no trade files found")
        return

    # Large rows-based auto-flush keeps HTTP requests big; the final flush on
    # exit from each file sends the remainder
    with TradeWriter(config.questdb, auto_flush_rows=100_000) as writer:
        for path in files:
            started = t.monotonic()
            rows = 0
            symbols: set[str] = set()

            for df in read_trades_csv(path, symbols=args.symbols):
                writer.write_frame(df)
                rows += len(df)
                symbols.update(df["symbol"].unique())

            writer.flush()
            logger.info(
                f"{path.name}: {rows} trades, {len(symbols)} symbols "
                f"in {t.monotonic() - started:.1f}s"
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Import Databento GLBX MDP3 trades CSVs into QuestDB",
    )

    parser.add_argument(
        "paths", nargs="+", help="Trade CSV files and/or directories containing them"
    )

    parser.add_argument(
        "--symbols",
        nargs="+",
        default=None,
        help="Only import these symbols (default: all, including spreads)",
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
