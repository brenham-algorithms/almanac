import argparse
import logging
import sys
import time as t

from almanac.config import AlmanacConfig
from almanac.reader import TradeReader
from almanac.sources import FNAME_RE, find_trade_files
from almanac.verify import compare, csv_symbols, farmer_ticks


def main(args) -> int:
    logger = logging.getLogger("verify_csv")
    logging.basicConfig(level=getattr(logging, args.level.upper(), logging.INFO))

    config = AlmanacConfig.load(args.config)
    files = find_trade_files(args.paths)
    if not files:
        logger.warning("no trade files found")
        return 1

    failed = 0
    with TradeReader(config.questdb) as reader:
        for path in files:
            started = t.monotonic()
            match = FNAME_RE.search(path.name)
            if match is None:
                logger.error(f"{path.name}: no date in the file name")
                failed += 1
                continue

            symbols = sorted(args.symbols or csv_symbols(path))
            actual = (
                (r.t, r.price, r.size, r.side, r.symbol)
                for r in reader.iter_day(symbols, match.group(1))
            )
            result = compare(farmer_ticks(path, symbols), actual)

            elapsed = t.monotonic() - started
            if result.ok:
                logger.info(
                    f"{path.name}: OK, {result.expected} trades, {len(symbols)} "
                    f"symbols in {elapsed:.1f}s"
                )
                continue

            failed += 1
            logger.error(
                f"{path.name}: MISMATCH, csv {result.expected} trades, "
                f"questdb {result.actual}"
            )
            if result.first_mismatch is not None:
                i, e, a = result.first_mismatch
                logger.error(f"  first difference at trade {i}: csv {e} questdb {a}")

    logger.info(f"{len(files) - failed}/{len(files)} files match")
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=(
            "Check that QuestDB returns the same trades, in the same order, as "
            "farmer's CsvTicker reads from each Databento CSV"
        ),
    )

    parser.add_argument(
        "paths", nargs="+", help="Trade CSV files and/or directories containing them"
    )

    parser.add_argument(
        "--symbols",
        nargs="+",
        default=None,
        help="Only compare these symbols (default: every symbol traded in the file)",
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
    sys.exit(main(args))
