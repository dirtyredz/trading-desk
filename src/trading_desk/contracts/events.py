"""Versioned, immutable inputs. Provider authority is assigned at the adapter."""

from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    schema_version: Literal[1] = 1
    mode: Literal["paper"] = "paper"
    run_id: str = "diagnostic"
    correlation_id: str


class Event(Record):
    event_id: str
    provider: str
    revision: str
    published_at: AwareDatetime
    received_at: AwareDatetime
    symbols: tuple[str, ...]
    category: Literal["earnings", "guidance", "analyst", "other"]
    primary: bool
    quantified: bool
    raw: str


def require_aware(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("aware timestamp required")
