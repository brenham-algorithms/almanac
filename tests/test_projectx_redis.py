import json
from datetime import datetime, timezone

from almanac.sources.projectx_redis import parse_message

RECV = datetime(2026, 7, 7, 13, 35, 48, 200000, tzinfo=timezone.utc)


def _payload(**overrides):
    trade = {
        "symbolId": "F.US.MNQ",
        "price": 29508.75,
        "timestamp": "2026-07-07T13:35:48.144+00:00",
        "type": 1,
        "volume": 3,
        "contractId": "CON.F.US.MNQ.U26",
    }
    trade.update(overrides)
    return json.dumps(trade).encode()


def test_sell_aggressor():
    row = parse_message(_payload(), {}, RECV, 42)
    assert row == {
        "ts": datetime(2026, 7, 7, 13, 35, 48, 144000, tzinfo=timezone.utc),
        "ts_recv": RECV,
        "source": "projectx",
        "symbol": "MNQU6",
        "contract_id": "CON.F.US.MNQ.U26",
        "price": 29508.75,
        "size": 3,
        "side": "A",
        "seq": 42,
    }


def test_buy_aggressor_and_root_map():
    row = parse_message(
        _payload(type=0, contractId="CON.F.US.CLE.U26"), {"CLE": "CL"}, RECV, 0
    )
    assert row is not None
    assert row["side"] == "B"
    assert row["symbol"] == "CLU6"


def test_zulu_timestamp():
    row = parse_message(_payload(timestamp="2026-07-07T13:35:48.144Z"), {}, RECV, 0)
    assert row is not None
    assert row["ts"] == datetime(2026, 7, 7, 13, 35, 48, 144000, tzinfo=timezone.utc)


def test_skips_non_standard_trades():
    assert parse_message(_payload(type=2), {}, RECV, 0) is None
