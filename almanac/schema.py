import psycopg

from .config import QuestDbConfig

SOURCE_DATABENTO = "databento"
SOURCE_PROJECTX = "projectx"

# seq is the uniqueness/ordering key within (ts, source, symbol):
#   databento: 0-based row number within the source CSV, so re-imports are idempotent
#              and genuine duplicate fills keep distinct keys
#   projectx:  per-process counter seeded from time.time_ns() at startup
DDL = """
CREATE TABLE IF NOT EXISTS {table} (
    ts            TIMESTAMP,
    ts_recv       TIMESTAMP,
    source        SYMBOL,
    symbol        SYMBOL,
    contract_id   SYMBOL,
    instrument_id LONG,
    price         DOUBLE,
    size          LONG,
    side          SYMBOL,
    flags         INT,
    exch_seq      LONG,
    seq           LONG
) TIMESTAMP(ts) PARTITION BY DAY WAL
DEDUP UPSERT KEYS(ts, source, symbol, seq)
"""


def ensure_schema(config: QuestDbConfig) -> None:
    # Create the table up front so ILP ingestion can't auto-create it with
    # inferred column types and without the DEDUP keys
    with psycopg.connect(config.pg_conninfo(), autocommit=True) as conn:
        conn.execute(DDL.format(table=config.table).encode())
