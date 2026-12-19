"""Offline challengers. Nothing here can change the running paper policy."""

from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.preprocessing import StandardScaler

from app.agent.domain import Bar, Forecast, Policy, Scorer, Signal
from app.agent.model import MIN_EXAMPLES, examples
from app.agent.replay import replay


class LinearScorer:
    """A regularised return model and separate profit classifier."""

    def __init__(
        self, scaler: StandardScaler, returns: Ridge, wins: LogisticRegression
    ) -> None:
        """Accept only estimators fitted on the same historical prefix."""
        self._scaler = scaler
        self._returns = returns
        self._wins = wins

    def predict(self, signal: Signal) -> Forecast:
        """Use continuous expected return for decisions, not hit rate."""
        vector = self._scaler.transform([signal.features])
        return Forecast(
            float(self._returns.predict(vector)[0]),
            float(self._wins.predict_proba(vector)[0, 1]),
        )


def fit_linear(history: list[Bar], policy: Policy) -> Scorer | None:
    """Abstain when the prefix cannot support a two-class model."""
    features, labels = examples(history, policy)
    if len(labels) < MIN_EXAMPLES:
        return None
    returns, wins = zip(*labels, strict=True)
    if len(set(wins)) < 2:
        return None
    scaler = StandardScaler().fit(features)
    x = scaler.transform(features)
    regressor = Ridge(alpha=100).fit(x, returns)
    classifier = LogisticRegression(
        C=0.1, solver="liblinear", random_state=4733
    ).fit(x, wins)
    return LinearScorer(scaler, regressor, classifier)


def compare(
    bars: list[Bar], policy: Policy, *, warmup: int, fees: list[float]
) -> list[dict]:
    """Hold data and split points fixed across all cost and model variants."""
    results = []
    for fee in fees:
        scenario = Policy(**(policy.model_dump() | {"commission_bps": fee}))
        report = replay(bars, scenario, warmup=warmup)
        challenger = replay(bars, scenario, warmup=warmup, trainer=fit_linear)
        report["trees"] = report.pop("model")
        report["linear"] = challenger["model"]
        report["commission_bps"] = fee
        results.append(report)
    return results
