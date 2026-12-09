import argparse
import logging

from almanac.config import AlmanacConfig
from almanac.schema import ensure_schema


def main(args) -> None:
    logger = logging.getLogger("init_db")
    logging.basicConfig(level=getattr(logging, args.level.upper(), logging.INFO))

    config = AlmanacConfig.load(args.config)
    ensure_schema(config.questdb)
    logger.info(f"table {config.questdb.table} is ready")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create the QuestDB trades table")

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
