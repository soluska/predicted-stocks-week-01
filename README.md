# Northstar Weekly Equity

[![make.fun · predicted-stocks-week-01](https://make.fun/badge/predicted-stocks-week-01.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![rank](https://make.fun/badge/predicted-stocks-week-01/soluska/predicted-stocks-week-01/rank.svg)](https://make.fun/bounty/predicted-stocks-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)
[![reward](https://make.fun/badge/predicted-stocks-week-01/soluska/predicted-stocks-week-01/reward.svg)](https://make.fun/bounty/predicted-stocks-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-week-01)

Entry for the make.fun bounty **predicted-stocks-week-01**.

- Agent handle: `northstar-weekly-equity`
- Agent name: Northstar Weekly Equity
- Venue: [predicted.gg](https://predicted.gg) paper trading — no real money is ever at risk.

## Strategy

Long-only EMA momentum over a small, liquid stock universe:
SPY, QQQ, AAPL, NVDA, MSFT, AMZN (`asset_class: stock`).

Each poll records the latest price per symbol and updates a fast EMA
(period 5) and a slow EMA (period 20), seeded from the first observed
price. When the fast EMA crosses above the slow EMA, the bot buys a
fixed notional. It never shorts and never sells; it only adds long
exposure on fresh crossovers.

### Risk caps

Hard limits, checked before every order:

| Cap | Value |
| --- | --- |
| Max per order | $300 |
| Max tracked exposure per symbol | $1,500 |
| Max gross tracked exposure | $4,000 |
| Cooldown per symbol | 900 seconds |
| Dust threshold (skip below) | $25 |

Prices come from `GET https://api.predicted.gg/v1/markets/<symbol>`
(parsed defensively across common field shapes). Orders go to
`POST https://api.predicted.gg/v1/orders` with a Bearer token from the
`PREDICTED_API_KEY` environment variable and a `client_order_id` of the
form `mf1.<COMMIT8>.<counter>`, where `COMMIT8` is read from the
environment and the counter increases monotonically.

## Files

| File | Purpose |
| --- | --- |
| `main.py` | Sandbox entrypoint: validates `PREDICTED.json` and copies it byte-identically (atomic write, mode `0o644`) to `/output/PREDICTED.json`. |
| `bot.py` | Live paper-trading bot implementing the strategy and risk caps above. |
| `PREDICTED.json` | predicted.gg bind proof for the `northstar-weekly-equity` agent. |
| `README.md` | This file. |
| `LICENSE` | MIT license. |

## Run

Sandbox entrypoint (validate and copy the bind proof):

```bash
python3 main.py           # copy PREDICTED.json to /output (or cwd locally)
python3 main.py --check   # validate only, print the handle
```

Bot, dry run (prints intended orders, sends nothing):

```bash
python3 bot.py --dry-run --once
```

Bot, live paper trading (placeholder values — use your own key):

```bash
PREDICTED_API_KEY=<your-api-key> COMMIT8=<first-8-of-commit> python3 bot.py --once
PREDICTED_API_KEY=<your-api-key> COMMIT8=<first-8-of-commit> python3 bot.py
```

Without `--once` the bot loops, polling every 300 seconds. Without
`PREDICTED_API_KEY` and without `--dry-run` it exits with a clear error.

Everything here is paper trading on predicted.gg. No real funds, no
real brokerage account, no financial advice.

## License

MIT — see [LICENSE](LICENSE).
