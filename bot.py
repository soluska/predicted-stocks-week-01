#!/usr/bin/env python3
"""Northstar Weekly Equity - live paper-trading bot for predicted.gg.

Entry for the make.fun bounty predicted-stocks-week-01. This is paper
trading on predicted.gg: no real money is ever at risk. Python 3.13,
standard library only.

Strategy (long-only EMA momentum):
  - Universe: SPY, QQQ, AAPL, NVDA, MSFT, AMZN (asset_class "stock").
  - Each poll records the latest price per symbol and updates a fast
    EMA (period 5) and a slow EMA (period 20) seeded from the first
    observed price.
  - Buy signal: fast EMA crosses above slow EMA (fast > slow while the
    previous poll had fast <= slow). Long-only: the bot never shorts
    and never sells; it only adds long exposure on fresh crossovers.
  - Position sizing is a fixed notional per order, clipped by the risk
    caps below.

Risk caps (hard limits, checked before every order):
  - Max $300 per order.
  - Max $1,500 tracked exposure per symbol.
  - Max $4,000 gross tracked exposure across all symbols.
  - 900 second cooldown per symbol between orders.
  - Orders under $25 (dust) are skipped.

API:
  - Prices: GET https://api.predicted.gg/v1/markets/<symbol>
    (parsed defensively; several common field shapes are accepted).
  - Orders: POST https://api.predicted.gg/v1/orders with
    "Authorization: Bearer <PREDICTED_API_KEY>".
  - client_order_id format: mf1.<COMMIT8>.<counter> where COMMIT8 comes
    from the COMMIT8 environment variable and counter increases
    monotonically for the life of the process.

Usage:
  python3 bot.py --dry-run          # print intended orders, send nothing
  python3 bot.py --once             # one poll cycle, then exit
  python3 bot.py                    # loop, polling every 300 seconds
  PREDICTED_API_KEY=... COMMIT8=abcd1234 python3 bot.py --once

Without PREDICTED_API_KEY and without --dry-run the bot exits with a
clear error instead of guessing.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

API_BASE = "https://api.predicted.gg/v1"
UNIVERSE = ("SPY", "QQQ", "AAPL", "NVDA", "MSFT", "AMZN")
ASSET_CLASS = "stock"

FAST_PERIOD = 5
SLOW_PERIOD = 20

MAX_ORDER_USD = 300.0
MAX_SYMBOL_USD = 1500.0
MAX_GROSS_USD = 4000.0
COOLDOWN_SECONDS = 900.0
DUST_USD = 25.0
POLL_SECONDS = 300.0
HTTP_TIMEOUT = 15.0


def ema_update(previous: float | None, price: float, period: int) -> float:
    if previous is None:
        return price
    alpha = 2.0 / (period + 1)
    return alpha * price + (1.0 - alpha) * previous


def extract_price(payload: object) -> float | None:
    """Pull a positive price out of a market payload, defensively.

    Accepts a bare number, or a dict (possibly nested under keys such as
    "market"/"data"/"result") carrying any of the usual price fields.
    Returns None when nothing usable is found.
    """
    if isinstance(payload, (int, float)) and not isinstance(payload, bool):
        return float(payload) if payload > 0 else None
    if isinstance(payload, str):
        try:
            value = float(payload)
        except ValueError:
            return None
        return value if value > 0 else None
    if isinstance(payload, list):
        for item in payload:
            price = extract_price(item)
            if price is not None:
                return price
        return None
    if not isinstance(payload, dict):
        return None
    for key in (
        "price",
        "last_price",
        "last",
        "mark_price",
        "close",
        "ask",
        "bid",
        "mid",
        "value",
    ):
        if key in payload:
            price = extract_price(payload[key])
            if price is not None:
                return price
    for key in ("market", "data", "result", "quote", "ticker"):
        if key in payload:
            price = extract_price(payload[key])
            if price is not None:
                return price
    return None


class PredictedClient:
    def __init__(self, api_key: str | None, commit8: str, dry_run: bool):
        self.api_key = api_key
        self.commit8 = commit8
        self.dry_run = dry_run
        self.counter = 0

    def _request(self, method: str, path: str, body: dict | None) -> object:
        url = API_BASE + path
        data = None
        headers = {"Accept": "application/json", "User-Agent": "northstar-weekly-equity/1.0"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            raw = response.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {}

    def fetch_price(self, symbol: str) -> float | None:
        try:
            payload = self._request("GET", f"/markets/{symbol}", None)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            print(f"{symbol}: price fetch failed: {exc}", file=sys.stderr)
            return None
        price = extract_price(payload)
        if price is None:
            print(f"{symbol}: no usable price in market payload", file=sys.stderr)
        return price

    def place_order(self, symbol: str, notional_usd: float, price: float) -> bool:
        self.counter += 1
        client_order_id = f"mf1.{self.commit8}.{self.counter}"
        qty = notional_usd / price
        order = {
            "symbol": symbol,
            "asset_class": ASSET_CLASS,
            "side": "buy",
            "type": "market",
            "qty": f"{qty:.6f}",
            "notional": f"{notional_usd:.2f}",
            "time_in_force": "day",
            "client_order_id": client_order_id,
        }
        if self.dry_run:
            print(f"[dry-run] would POST /orders {json.dumps(order, sort_keys=True)}")
            return True
        try:
            result = self._request("POST", "/orders", order)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            print(f"{symbol}: order failed: {exc}", file=sys.stderr)
            return False
        print(f"{symbol}: order accepted {json.dumps(result, sort_keys=True)[:300]}")
        return True


class SymbolState:
    def __init__(self) -> None:
        self.fast_ema: float | None = None
        self.slow_ema: float | None = None
        self.was_above = False
        self.tracked_usd = 0.0
        self.last_order_at = 0.0


class Bot:
    def __init__(self, client: PredictedClient):
        self.client = client
        self.states = {symbol: SymbolState() for symbol in UNIVERSE}

    def gross_tracked(self) -> float:
        return sum(state.tracked_usd for state in self.states.values())

    def order_size(self, state: SymbolState, now: float) -> float:
        if now - state.last_order_at < COOLDOWN_SECONDS and state.last_order_at:
            return 0.0
        size = min(
            MAX_ORDER_USD,
            MAX_SYMBOL_USD - state.tracked_usd,
            MAX_GROSS_USD - self.gross_tracked(),
        )
        return size if size >= DUST_USD else 0.0

    def cycle(self) -> None:
        now = time.monotonic()
        for symbol in UNIVERSE:
            price = self.client.fetch_price(symbol)
            if price is None:
                continue
            state = self.states[symbol]
            state.fast_ema = ema_update(state.fast_ema, price, FAST_PERIOD)
            state.slow_ema = ema_update(state.slow_ema, price, SLOW_PERIOD)
            above = state.fast_ema > state.slow_ema
            crossed_up = above and not state.was_above
            state.was_above = above
            print(
                f"{symbol}: price={price:.2f} ema{FAST_PERIOD}={state.fast_ema:.2f} "
                f"ema{SLOW_PERIOD}={state.slow_ema:.2f} tracked=${state.tracked_usd:.2f}"
            )
            if not crossed_up:
                continue
            size = self.order_size(state, now)
            if size <= 0:
                print(f"{symbol}: crossover ignored (cap, cooldown, or dust)")
                continue
            if self.client.place_order(symbol, size, price):
                state.tracked_usd += size
                state.last_order_at = now


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Northstar Weekly Equity - predicted.gg paper-trading bot"
    )
    parser.add_argument("--dry-run", action="store_true", help="print orders, send nothing")
    parser.add_argument("--once", action="store_true", help="run one poll cycle and exit")
    args = parser.parse_args(argv)

    api_key = os.environ.get("PREDICTED_API_KEY", "").strip() or None
    if not api_key and not args.dry_run:
        print(
            "error: PREDICTED_API_KEY is not set. Set it for live paper "
            "trading, or pass --dry-run to print intended orders only.",
            file=sys.stderr,
        )
        return 2
    commit8 = (os.environ.get("COMMIT8", "").strip() or "00000000")[:8]

    bot = Bot(PredictedClient(api_key, commit8, args.dry_run))
    if args.once:
        bot.cycle()
        return 0
    print(
        f"Northstar Weekly Equity polling {', '.join(UNIVERSE)} "
        f"every {POLL_SECONDS:.0f}s (paper trading, dry_run={args.dry_run})"
    )
    try:
        while True:
            bot.cycle()
            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        print("stopped")
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
