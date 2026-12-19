"""Train only on outcomes completed within the supplied history."""

from collections.abc import Callable

from sklearn.ensemble import ExtraTreesRegressor

from app.agent.domain import Bar, Forecast, Policy, Scorer, Signal
from app.agent.execution import bar_exit, next_stop, proceeds, unit_cost
from app.agent.signals import LOOKBACK, observe

type Trainer = Callable[[list[Bar], Policy], Scorer | None]
MIN_EXAMPLES = 100


def outcome(
    signal: Signal, future: list[Bar], policy: Policy, *, trailing: bool = False
) -> float | None:
    """Label the hypothetical next-open buy, including the entry bar."""
    if len(future) != policy.horizon or not future[0].volume:
        return None
    if future[-1].session_end != signal.bar.session_end:
        return None
    price = future[0].open
    if not 0 < signal.stop < price < signal.target:
        return None
    stop = signal.stop
    distance = price - stop if trailing else None
    for offset, bar in enumerate(future, start=1):
        exit_fill = bar_exit(stop, signal.target, bar, offset == policy.horizon)
        if exit_fill:
            credit = proceeds(exit_fill[1], policy)
            return (credit / unit_cost(price, policy) - 1) * 10_000
        stop = next_stop(stop, price, distance, bar)
    # No print at the deadline is not evidence of a fill.
    return None


class TreeScorer:
    """Joint conditional mean net return and positive-return frequency."""

    def __init__(self, estimator: ExtraTreesRegressor) -> None:
        """Keep sklearn details outside strategy and execution code."""
        self._estimator = estimator

    def predict(self, signal: Signal) -> Forecast:
        """Return uncalibrated estimates, not an instruction to trade."""
        net, win = self._estimator.predict([signal.features])[0]
        return Forecast(float(net), float(win))


def examples(
    history: list[Bar], policy: Policy
) -> tuple[list[tuple[float, ...]], list[tuple[float, float]]]:
    """Give challengers identical features and only completed labels."""
    features, labels = [], []
    for i in range(LOOKBACK, len(history) - policy.horizon):
        if not history[i].volume:
            continue
        signal = observe(history, i)
        net = outcome(signal, history[i + 1 : i + 1 + policy.horizon], policy)
        if net is not None:
            features.append(signal.features)
            labels.append((net, float(net > 0)))
    return features, labels


def train(history: list[Bar], policy: Policy) -> Scorer | None:
    """Fit a bounded forest; never impute an unresolved outcome as a loss."""
    features, labels = examples(history, policy)
    if len(labels) < MIN_EXAMPLES:
        return None
    estimator = ExtraTreesRegressor(
        n_estimators=64,
        min_samples_leaf=10,
        max_depth=6,
        random_state=4733,
        n_jobs=1,
    )
    return TreeScorer(estimator.fit(features, labels))
