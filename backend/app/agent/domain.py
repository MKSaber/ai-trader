"""Immutable contracts shared by historical and forward paper runs."""

from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Record(BaseModel):
    """Reject unexpected fields, non-finite numbers and in-place edits."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Policy(Record):
    """One unleveraged GBP book. Rates are per side in basis points."""

    interval: Literal[5, 15, 60, 240, 1440] = 15
    horizon: int = Field(default=8, ge=1, le=24)
    cash: float = Field(default=20_000, gt=0)
    commission_bps: float = Field(default=80, ge=0, le=500)
    purchase_tax_bps: float = Field(default=0, ge=0, le=500)
    spread_bps: float = Field(default=10, ge=0, le=500)
    slippage_bps: float = Field(default=5, ge=0, le=500)
    max_spread_bps: float = Field(default=30, gt=0, le=500)
    risk_fraction: float = Field(default=0.005, gt=0, le=0.05)
    position_fraction: float = Field(default=0.25, gt=0, le=1)
    max_drawdown: float = Field(default=0.03, gt=0, lt=1)
    min_edge_bps: float = Field(default=10, ge=0)
    asset: Literal["spot", "equity"] = "spot"

    @property
    def seconds(self) -> int:
        """Return the required spacing of successive candle starts."""
        return self.interval * 60


class Bar(Record):
    """One closed interval in GBP, timestamped at its start in Unix seconds."""

    start: int = Field(ge=0)
    open: float
    high: float
    low: float = Field(gt=0)
    close: float
    volume: float = Field(ge=0)
    session_end: int | None = None

    @model_validator(mode="after")
    def validate_range(self) -> "Bar":
        """Disallow malformed candle geometry before any signal calculation."""
        if not all(self.low <= x <= self.high for x in (self.open, self.close)):
            raise ValueError("OHLC prices outside candle range")
        return self


@dataclass(frozen=True)
class Signal:
    """Causal context, independent of fills, account state and the scorer."""

    bar: Bar
    features: tuple[float, ...]
    setup: str | None
    support: float
    resistance: float | None
    stop: float
    target: float


@dataclass(frozen=True)
class Forecast:
    """Predicted net return and fraction profitable, not a guarantee."""

    net_bps: float
    win_probability: float


class Scorer(Protocol):
    """Adapter for a fitted estimator. No access to future prices."""

    def predict(self, signal: Signal) -> Forecast:
        """Score a single confirmed signal."""
        ...


class Position(Record):
    """A simulated buy with fixed protection and a time limit."""

    opened: int
    expires: int
    quantity: float = Field(gt=0)
    entry: float = Field(gt=0)
    debit: float = Field(gt=0)
    stop: float = Field(gt=0)
    target: float = Field(gt=0)
    setup: str


class Book(Record):
    """Persistent account state; a drawdown halt is latched across restarts."""

    cash: float = Field(ge=0)
    peak: float = Field(gt=0)
    position: Position | None = None
    halted: bool = False
    worst_drawdown: float = 0
    last_signal: int = -1
    pending_exit: str | None = None


class Trade(Record):
    """Round trip with costs already included in net profit."""

    position: Position
    exited: int
    price: float
    reason: str
    net_gbp: float


class Quote(Record):
    """Top level only; timestamp is the server snapshot, not order age."""

    timestamp: int
    ask: float = Field(gt=0)
    bid: float = Field(gt=0)
    ask_size: float = Field(gt=0)
    bid_size: float = Field(gt=0)

    @model_validator(mode="after")
    def validate_spread(self) -> "Quote":
        """Reject locked and crossed snapshots."""
        if self.ask <= self.bid:
            raise ValueError("Invalid spread")
        return self

    @property
    def imbalance(self) -> float:
        """Normalise displayed size; this is not signed order flow."""
        return (self.bid_size - self.ask_size) / (self.bid_size + self.ask_size)
