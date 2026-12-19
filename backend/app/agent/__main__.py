"""Run `python -m app.agent --help` from the backend directory."""

import argparse
import json
from contextlib import closing
from pathlib import Path

import httpx

from app.agent import feeds
from app.agent.domain import Policy
from app.agent.experiment import compare
from app.agent.journal import Journal
from app.agent.monitor import watch
from app.agent.replay import replay


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="V3 GBP paper simulator only")
    parser.add_argument("--policy", type=Path, help="JSON overrides for Policy")
    commands = parser.add_subparsers(dest="command", required=True)
    backtest = commands.add_parser("replay", help="Compare rules vs ML")
    backtest.add_argument("--csv", type=Path, help="Offline closed-bar input")
    backtest.add_argument(
        "--symbol", required=True, help="BTC, ETH, SOL or CSV symbol"
    )
    backtest.add_argument("--warmup", type=int, default=360)
    backtest.add_argument(
        "--compare-fees",
        type=float,
        nargs="+",
        metavar="BPS",
        help="Run tree and linear challengers on the same per-side fee grid",
    )
    for name in ("watch", "status"):
        command = commands.add_parser(name)
        command.add_argument("--journal", type=Path, required=True)
        command.add_argument(
            "--symbols",
            nargs="+",
            choices=list(feeds.PAIRS),
            default=list(feeds.PAIRS),
        )
    return parser


def _simulate(args: argparse.Namespace, policy: Policy) -> dict:
    if args.csv:
        bars = feeds.read_csv(args.csv, args.symbol, policy)
        source = f"unverified CSV: {args.csv.name}"
    else:
        if args.symbol not in feeds.PAIRS:
            raise ValueError("Select BTC, ETH or SOL, or supply --csv")
        with httpx.Client(timeout=5) as client:
            bars = feeds.candles(client, args.symbol, policy)
        source = "Kraken spot OHLC"
    report = {
        "source": source,
        "symbol": args.symbol,
        "paper": True,
        "policy": policy.model_dump(),
    }
    if args.compare_fees:
        report["scenarios"] = compare(
            bars, policy, warmup=args.warmup, fees=args.compare_fees
        )
    else:
        report.update(replay(bars, policy, warmup=args.warmup))
    return report


def _run(args: argparse.Namespace, policy: Policy) -> dict:
    if args.command == "replay":
        return _simulate(args, policy)
    if policy.asset != "spot":
        raise ValueError("The public monitor supports spot only")
    if args.command == "status" and not args.journal.is_file():
        raise ValueError("Journal does not exist")
    with closing(Journal(args.journal)) as journal:
        if args.command == "watch":
            with httpx.Client(timeout=5) as client:
                watch(client, journal, args.symbols, policy)
        status = {}
        for symbol in args.symbols:
            count, timestamp, event = journal.latest(symbol, policy)
            status[symbol] = {
                "events": count,
                "timestamp": timestamp,
                **event.model_dump(),
            }
        return {"paper": True, "policy": policy.model_dump(), "books": status}


def main() -> None:
    """Fail explicitly on bad input; never replace market data with fixtures."""
    parser = _parser()
    args = parser.parse_args()
    try:
        policy = (
            Policy.model_validate_json(args.policy.read_bytes())
            if args.policy
            else Policy()
        )
        print(json.dumps(_run(args, policy), indent=2, allow_nan=False))
    except (OSError, httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
