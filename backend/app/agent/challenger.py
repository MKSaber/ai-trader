"""Offline v3.1: one rolling, calibrated model per spot market."""

from dataclasses import dataclass, replace
from statistics import fmean

import numpy as np
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.linear_model import LogisticRegression

from app.agent.binance import Market
from app.agent.domain import Book, Forecast, Policy, Signal
from app.agent.execution import Lots, entry_guard
from app.agent.model import MIN_EXAMPLES, outcome
from app.agent.replay import Run, advance
from app.agent.signals import observe, validate_series
from app.agent.strategy import Decision, decide

DAY = 96
FIT = 90 * DAY
CALIBRATE = 28 * DAY
REFIT = 7 * DAY
MIN_CALIBRATION = 48


def history_length(policy: Policy) -> int:
    """Include a day of features and two complete label embargoes."""
    return DAY + FIT + CALIBRATE + 2 * policy.horizon


def context(market: Market, index: int) -> tuple[Signal, str | None]:
    """Require supportive rolling returns, never unfinished clock candles."""
    if index < DAY:
        raise ValueError("Need a full day of prior closes")
    bars = market.bars
    signal = observe(bars, index)
    fast = market.fast[index]
    hour, four, day = (
        signal.bar.close / bars[index - n].close - 1 for n in (4, 16, DAY)
    )
    features = signal.features + (fast, four, day)
    signal = replace(signal, features=features)
    if four <= 0 and day <= 0:
        return signal, "bearish_regime"
    if fast <= 0 or hour <= 0:
        return signal, "unconfirmed"
    return signal, None


@dataclass(frozen=True)
class Sample:
    """Index of the decision close, feature vector and settled net bps."""

    index: int
    features: tuple[float, ...]
    net: float


def settled(
    market: Market,
    policy: Policy,
    start: int,
    through: int,
    *,
    confirmed_only: bool = True,
) -> list[Sample]:
    """Never access bars later than the supplied inclusive decision close."""
    rows = []
    for i in range(start, through - policy.horizon + 1):
        signal, rejection = context(market, i)
        if not signal.setup or (confirmed_only and rejection):
            continue
        future = market.bars[i + 1 : i + 1 + policy.horizon]
        if entry_guard(signal, signal.bar.close, policy) or entry_guard(
            signal, future[0].open, policy
        ):
            continue
        net = outcome(signal, future, policy, trailing=True)
        if net is not None:
            rows.append(Sample(i, signal.features, net))
    return rows


def split(
    rows: list[Sample], close: int, horizon: int
) -> tuple[list[Sample], list[Sample]]:
    """Purge labels spanning either fit/calibration or calibration/test."""
    boundary = close + 1 - horizon - CALIBRATE
    first = boundary - horizon - FIT
    fit = [r for r in rows if first <= r.index < boundary - horizon]
    calibration = [r for r in rows if boundary <= r.index <= close - horizon]
    return fit, calibration


@dataclass(frozen=True)
class RankedForecast(Forecast):
    """Keep the unadjusted forest rank separate from calibrated edge."""

    top_quartile: bool


@dataclass(frozen=True)
class Calibrated:
    """Calibration can penalise, but never increase, estimated edge."""

    forest: ExtraTreesRegressor
    sigmoid: LogisticRegression
    cutoff: float
    enabled: bool

    def predict(self, signal: Signal) -> RankedForecast:
        """Charge excess win probability against the full bracket width."""
        net, raw = self.forest.predict([signal.features])[0]
        win = self.sigmoid.predict_proba([[raw]])[0, 1]
        width = (signal.target - signal.stop) / signal.bar.close * 10_000
        edge = net - max(0.0, raw - win) * width
        return RankedForecast(float(edge), float(win), bool(net >= self.cutoff))


def fit_model(
    fit: list[Sample], calibration: list[Sample]
) -> Calibrated | None:
    """Enable a coin only after positive held-out top-quartile returns."""
    if len(fit) < MIN_EXAMPLES or len(calibration) < MIN_CALIBRATION:
        return None
    wins = [r.net > 0 for r in calibration]
    if len(set(wins)) < 2 or len({r.net > 0 for r in fit}) < 2:
        return None
    forest = ExtraTreesRegressor(
        n_estimators=64,
        min_samples_leaf=10,
        max_depth=6,
        random_state=4733,
        n_jobs=1,
    ).fit([r.features for r in fit], [(r.net, r.net > 0) for r in fit])
    estimates = forest.predict([r.features for r in calibration])
    sigmoid = LogisticRegression(random_state=4733).fit(estimates[:, 1:], wins)
    cutoff = float(np.quantile(estimates[:, 0], 0.75))
    top = [
        row.net
        for row, prediction in zip(calibration, estimates, strict=True)
        if prediction[0] >= cutoff
    ]
    return Calibrated(forest, sigmoid, cutoff, fmean(top) > 0)


def choose(
    book: Book,
    signal: Signal,
    rejection: str | None,
    policy: Policy,
    model: Calibrated | None,
) -> Decision:
    """A disabled coin's allocation remains idle until the next refit."""
    eligible = decide(book, signal, policy, None, baseline=True)
    if eligible.reason != "enter":
        return eligible
    if rejection:
        return Decision(rejection)
    choice = decide(book, signal, policy, model)
    if model and not model.enabled:
        return Decision("coin_paused", choice.forecast)
    if (
        isinstance(choice.forecast, RankedForecast)
        and not choice.forecast.top_quartile
    ):
        return Decision("below_quartile", choice.forecast)
    return choice


def confirmed_control(market: Market, policy: Policy, lots: Lots) -> dict:
    """Isolate regime, timeframe and exit rules without the learned gates."""
    run = Run(
        Book(cash=policy.cash, peak=policy.cash), lots=lots, trailing=True
    )
    bars = market.bars
    for i in range(history_length(policy) - 1, len(bars) - 1):
        signal, rejection = context(market, i)
        eligible = decide(run.book, signal, policy, None, baseline=True)
        enter = (
            i + policy.horizon < len(bars)
            and eligible.reason == "enter"
            and not rejection
        )
        advance(run, bars[i + 1], policy, enter=enter, signal=signal)
    return run.report(policy)


def challenge(
    market: Market,
    policy: Policy,
    lots: Lots,
    *,
    confirmed_only: bool = True,
) -> dict:
    """Walk forward, incrementally admitting only fully matured observations."""
    bars = market.bars
    validate_series(bars, policy)
    first = history_length(policy) - 1
    if policy.interval != 15 or len(bars) <= first + policy.horizon:
        raise ValueError("Need full training and holdout on 15-minute bars")
    run = Run(
        Book(cash=policy.cash, peak=policy.cash), lots=lots, trailing=True
    )
    rows: list[Sample] = []
    refits = []
    model = None
    cursor = DAY
    for i in range(first, len(bars) - 1):
        if (i - first) % REFIT == 0:
            rows.extend(
                settled(
                    market, policy, cursor, i, confirmed_only=confirmed_only
                )
            )
            fit, calibration = split(rows, i, policy.horizon)
            model = fit_model(fit, calibration)
            refits.append(
                {
                    "open": bars[i + 1].start,
                    "fit": len(fit),
                    "calibration": len(calibration),
                    "enabled": model.enabled if model else None,
                }
            )
            cursor = i - policy.horizon + 1
        signal, rejection = context(market, i)
        choice = Decision("end_of_test")
        if i + policy.horizon < len(bars):
            choice = choose(run.book, signal, rejection, policy, model)
            run.reasons[choice.reason] += 1
        advance(
            run,
            bars[i + 1],
            policy,
            enter=choice.reason == "enter",
            signal=signal,
        )
        if choice.forecast:
            run.evaluate(
                signal,
                bars[i + 1 : i + 1 + policy.horizon],
                choice.forecast.win_probability,
                policy,
            )
    return run.report(policy) | {"refits": refits}
