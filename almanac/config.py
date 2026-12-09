from typing import Dict

import yaml
from pydantic import BaseModel, Field


class QuestDbConfig(BaseModel):
    host: str = "localhost"
    ilp_port: int = 9000
    pg_port: int = 8812
    user: str = "admin"
    password: str = "quest"
    table: str = "trades"

    def ilp_conf(self, **extra: str | int) -> str:
        conf = (
            f"http::addr={self.host}:{self.ilp_port};"
            f"username={self.user};password={self.password};"
        )
        for key, value in extra.items():
            conf += f"{key}={value};"
        return conf

    def pg_conninfo(self) -> str:
        return (
            f"host={self.host} port={self.pg_port} user={self.user} "
            f"password={self.password} dbname=qdb"
        )


class RedisConfig(BaseModel):
    host: str = "localhost"
    port: int = 6379
    channel_pattern: str = "ticks:*"


class SymbolsConfig(BaseModel):
    # ProjectX contract root -> CME root, e.g. CLE -> CL
    root_map: Dict[str, str] = Field(default_factory=dict)


class AlmanacConfig(BaseModel):
    questdb: QuestDbConfig = Field(default_factory=QuestDbConfig)
    redis: RedisConfig = Field(default_factory=RedisConfig)
    symbols: SymbolsConfig = Field(default_factory=SymbolsConfig)

    @classmethod
    def load(cls, path: str) -> "AlmanacConfig":
        with open(path, "r") as f:
            raw = yaml.safe_load(f) or {}

        return cls.model_validate(raw)
