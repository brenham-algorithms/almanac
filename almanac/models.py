from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class TradeRow:
    """
    A single trade as read back from QuestDB. Field names mirror farmer's
    Tick so consumers can convert with Tick(**asdict(row)).
    """

    t: datetime
    price: float
    size: int
    side: str
    symbol: str
