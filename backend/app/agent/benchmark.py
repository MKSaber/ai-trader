"""Compare the paper agents in three equal Binance USDT accounts."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from math import isfinite
from pathlib import Path

from app.agent.binance import LOT_PRECISION, load, timestamp
from app.agent.challenger import challenge, confirmed_control, history_length
from app.agent.domain import Policy
from app.agent.execution import Lots, proceeds, unit_cost
from app.agent.replay import TRAIN_BARS, replay


def account(report: dict) -> dict:
    """Normalise legacy numeric ledger fields to the actual quote currency."""
    ledger = report["ledger"]
    gross = sum(
        (t["price"] - t["position"]["entry"]) * t["position"]["quantity"]
        for t in ledger
    )
    for trade in ledger:
        trade["net_usdt"] = trade.pop("net_gbp")
    net = sum(t["net_usdt"] for t in ledger)
    if abs(net - report.pop("net_gbp")) > 0.00501:
        raise ValueError("Unreconciled trade ledger")
    return report | {
        "wins": sum(t["net_usdt"] > 0 for t in ledger),
        "net_usdt": net,
        "gross_usdt": gross,
        "cost_usdt": gross - net,
    }


def compare_coin(
    symbol: str, data: Path, start: int, end: int, policy: Policy
) -> dict:
    """Use the same test opens, risk budget and order filters for each arm."""
    lots = Lots(LOT_PRECISION[symbol], 5)
    prior = history_length(policy)
    market = load(
        data / f"{symbol}USDT.csv", start - prior * policy.seconds, end
    )
    bars = market.bars
    control = replay(
        bars[prior - TRAIN_BARS :], policy, warmup=TRAIN_BARS - 1, lots=lots
    )
    first = bars[prior].open
    debit = unit_cost(first, policy)
    units = lots.round_down(
        policy.cash * policy.position_fraction / debit, first
    )
    return {
        "v3": account(control["model"]),
        "v3.1": account(challenge(market, policy, lots)),
        "broad_fit": account(
            challenge(market, policy, lots, confirmed_only=False)
        ),
        "confirmed": account(confirmed_control(market, policy, lots)),
        "passive_net_usdt": units * (proceeds(bars[-1].close, policy) - debit),
        "market_return_pct": 100 * (bars[-1].close / first - 1),
    }


def portfolio(
    coins: dict, name: str, cash: float, opening: float, closing: float
) -> dict:
    """Isolate trading P&L at fixed FX from the end-date GBP valuation."""
    accounts = [coin[name] for coin in coins.values()]
    net = sum(a["net_usdt"] for a in accounts)
    final = (cash / opening + net) * closing
    return {
        "trades": sum(a["trades"] for a in accounts),
        "wins": sum(a["wins"] for a in accounts),
        "gross_fixed_gbp": sum(a["gross_usdt"] for a in accounts) * opening,
        "cost_fixed_gbp": sum(a["cost_usdt"] for a in accounts) * opening,
        "net_fixed_gbp": net * opening,
        "return_fixed_pct": 100 * net * opening / cash,
        "final_gbp": final,
        "return_gbp_pct": 100 * (final / cash - 1),
        "vs_idle_gbp": net * closing,
    }


def main() -> None:
    """Emit an auditable JSON report, without contacting an exchange."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--start", type=timestamp, required=True)
    parser.add_argument("--end", type=timestamp, required=True)
    parser.add_argument("--opening-fx", type=float, required=True)
    parser.add_argument("--closing-fx", type=float, required=True)
    parser.add_argument("--cash", type=float, default=5000)
    args = parser.parse_args()
    cash, opening, closing = args.cash, args.opening_fx, args.closing_fx
    if not all(isfinite(v) and v > 0 for v in (cash, opening, closing)):
        parser.error("Cash and GBP per USDT must be positive and finite")
    policy = Policy(cash=cash / opening / len(LOT_PRECISION), commission_bps=10)
    with ProcessPoolExecutor(max_workers=3) as pool:
        jobs = {
            symbol: pool.submit(
                compare_coin, symbol, args.data, args.start, args.end, policy
            )
            for symbol in LOT_PRECISION
        }
        coins = {symbol: job.result() for symbol, job in jobs.items()}
    report = {
        "start": args.start,
        "end": args.end,
        "cash_gbp": cash,
        "opening_fx": opening,
        "closing_fx": closing,
        "policy_usdt": policy.model_dump(),
        "idle_final_gbp": cash / opening * closing,
        "passive_net_fixed_gbp": opening
        * sum(c["passive_net_usdt"] for c in coins.values()),
        "v3": portfolio(coins, "v3", cash, opening, closing),
        "v3.1": portfolio(coins, "v3.1", cash, opening, closing),
        "broad_fit": portfolio(coins, "broad_fit", cash, opening, closing),
        "confirmed": portfolio(coins, "confirmed", cash, opening, closing),
        "coins": coins,
    }
    print(json.dumps(report, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
