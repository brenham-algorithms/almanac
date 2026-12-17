# almanac

Tick storage for backtesting. Records live ticks published by [distributor](https://github.com/brenham-algorithms/distributor) to Redis, imports historical Databento CSVs, and stores both in QuestDB. Farmer reads them back through `almanac.reader` instead of parsing CSVs.

## Architecture

```
distributor ──PUBLISH ticks:*──► Redis ──PSUBSCRIBE──► entrypoints/subscribe.py ─┐
                                                                                 ├─ ILP/HTTP :9000 ─► QuestDB `trades`
Databento CSVs ─────────────────────────────────────► entrypoints/import_csv.py ─┘
                                                                                                    │ PG wire :8812
farmer (QuestDbTicker / QuestDbAggregator) ◄── almanac.reader.TradeReader ◄─────────────────────────┘
```

## Table

One table, `trades`, partitioned by day, with a `source` column so backtests choose which feed they replay:

| column | type | notes |
|---|---|---|
| `ts` | TIMESTAMP | designated; Databento `ts_event` / ProjectX `timestamp` (µs, truncated) |
| `ts_recv` | TIMESTAMP | Databento `ts_recv` / almanac receive time for live ticks |
| `source` | SYMBOL | `databento` or `projectx` |
| `symbol` | SYMBOL | CME style: `MNQU6`, `CLF6`, `CLF6-CLG6` |
| `contract_id` | SYMBOL | ProjectX contract id (live only) |
| `instrument_id` | LONG | Databento instrument id (historical only) |
| `price` | DOUBLE | |
| `size` | LONG | |
| `side` | SYMBOL | `B` buy aggressor, `A` sell aggressor, `N` none |
| `flags` | INT | Databento flags (historical only) |
| `exch_seq` | LONG | Databento `sequence` (historical only) |
| `seq` | LONG | uniqueness/ordering key, see below |

`DEDUP UPSERT KEYS(ts, source, symbol, seq)` makes CSV re-imports idempotent:

- **Databento rows:** `seq` is the row number in the source file. Identical fills that legitimately repeat in the data keep distinct keys.
- **Live rows:** `seq` is a counter seeded from `time.time_ns()` at startup.

The reader orders by `(ts_recv, seq)`. That reproduces CSV file order exactly, which is also the order farmer's `CsvTicker` replays in.

ProjectX contract ids are converted to CME symbols: `CON.F.US.MNQ.U26` → `MNQU6`. Roots that differ are mapped by `symbols.root_map` in config (`CLE` → `CL`).

## Setup

```bash
python -m venv venv
source venv/bin/activate
pip install setuptools
pip install -e .
cp config.example.yaml config.yaml
docker compose up -d   # QuestDB; console at http://localhost:9000
```

Requires Python 3.12+, plus the Redis instance distributor publishes to.

## Usage

Record live ticks (handles Ctrl-C and SIGTERM by flushing buffered rows):

```bash
python entrypoints/subscribe.py --config config.yaml --level info
```

Import historical CSVs (files or directories; safe to re-run):

```bash
python entrypoints/import_csv.py --config config.yaml ~/Code/farmer/backtest/testdata
python entrypoints/import_csv.py --config config.yaml data/ --symbols MNQU6 MNQZ6
```

Create the table without ingesting anything:

```bash
python entrypoints/init_db.py --config config.yaml
```

Read ticks back:

```python
from almanac import AlmanacConfig, TradeReader

config = AlmanacConfig.load("config.yaml")
with TradeReader(config.questdb) as reader:
    for trade in reader.iter_day(["CLF6", "CLG6"], "20251201", source="databento"):
        ...  # TradeRow(t, price, size, side, symbol), field-compatible with farmer's Tick
```

A backtest date `YYYYMMDD` covers `[00:00Z, next day 00:00Z)` in `ts_recv`, the same split as Databento's daily files. A trade executed just before midnight and received just after belongs to the next day, as in the files.

`has_day(symbols, date, source)` tells whether `iter_day` would return anything, without reading the day; backtests use it to skip days with no data, as they skip missing CSV files. Rows are streamed in chunks of 10,000 (`STREAM_CHUNK`), which keeps memory flat for a full day while fetching about as fast as `fetchall`.

## Docker

On the server, QuestDB and the subscriber run in the farmer repo's `docker-compose.yaml`, with almanac cloned next to farmer and distributor. That config.yaml uses the service names as hosts:

```yaml
questdb:
  host: "questdb"
redis:
  host: "redis"
```

The `docker-compose.yaml` in this repo starts QuestDB alone, for local development.

## Development

```bash
make lint isort mypy test   # unit tests
make integration            # roundtrip against a running QuestDB
```

## Project Structure

```
almanac/
    config.py               # YAML config models
    schema.py               # trades DDL, ensure_schema()
    symbols.py              # ProjectX contract id -> CME symbol
    writer.py               # TradeWriter (QuestDB ILP/HTTP)
    reader.py               # TradeReader (PG wire, streamed)
    sources/
        databento_csv.py    # CSV -> DataFrames in table shape
        projectx_redis.py   # Redis pub/sub -> rows
entrypoints/
    subscribe.py            # Redis -> QuestDB
    import_csv.py           # CSV -> QuestDB
    init_db.py              # create table
```

## Related Repos

- [distributor](https://github.com/brenham-algorithms/distributor): publishes the live ticks almanac records
- [farmer](https://github.com/brenham-algorithms/farmer): trading strategy engine; backtests read from almanac
