[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/arwin0204/btc-race-4h-20261201-1000/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/arwin0204/btc-race-4h-20261201-1000/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)

# BTC scalp race bot — `btc-race-4h-20261201-1000`

A bot for the make.fun bounty **"BTC scalp race on 1-minute bars"**
(slug `btc-race-4h-20261201-1000`, $100 prize pool). It trades Coinbase
Wrapped BTC (CBBTC) against USDC on 1-minute bars, long-only, starting
from 1,000 USDC of paper money.

## Strategy

**Always-long core with pace-controlled churn.** The dev window (1,440
one-minute bars) drifts up ~+290 bps, but 1-minute returns are almost
pure noise (stdev ~7.5 bps, lag-1 autocorrelation +0.11), and a round
trip costs ~15 bps at small size (4 bps fee + 2 bps slippage + pool
impact). Every price signal tested on the dev window — EMA crosses,
N-bar momentum, dip-buying with fixed targets, crash exits — lost money
after costs; EMA crosses were the worst (whipsaw). Buy-and-hold nets
about +25 USDC on the dev window. So this bot stays long: no trend
exits, no stop-loss.

The race guardrail needs at least 20 filled trades in 240 bars, so the
bot churns a small 150 USDC sleeve: it sells a 150 USDC slice when its
trade pace falls behind, then buys it back one bar later. A 150 USDC
round trip costs only ~0.24 USDC. The pace rule (one trade per 8 bars
until 30 trades, then one per 60 bars) guarantees 30+ trades in any
240-bar window while keeping churn cheap.

Why 150 USDC slices, not 100: after a 100 USDC sell the proceeds are
~99.94 USDC, below the 100 USDC minimum buy notional, so a 100 USDC
sleeve can never rebuy — it jams after one round trip. A 150 USDC slice
always leaves enough cash to buy back. Entry is sliced the same way
(150 USDC per bar), which also cuts pool impact versus going all-in at
once.

Parameters (`main.py`):

| Parameter | Value |
|---|---|
| Slice size | 150 USDC |
| Minimum buy notional | 100 USDC |
| `max_slippage_bps` | 150 (1.5%) |
| Pace phase 1 | 1 trade / 8 bars until 30 trades |
| Pace phase 2 | 1 trade / 60 bars after that |
| Rebuy gap after a sell | 2 bars |

Local grade on the dev window (kit CLI, `--driver process`, two runs,
identical `result_sha256`): net PnL **+20.066871 USDC**, 51 trades,
max drawdown 3.4856%, fees 3.446525 USDC (net PnL at 2x fees
+16.555434 USDC), 0 rejected orders, guardrails met. Fresh 240-bar
windows (local simulator): 31 trades each, worst PnL about −15.6 USDC
(down windows), best about +19.5 USDC.

## Files

- `main.py` — the entrypoint (Python 3.13, stdlib only).
- `vendor/makefun_bars.py` — byte-for-byte copy of the kit's Python SDK
  shim (excluded from authorship counts).
- `README.md`, `LICENSE` (MIT), `.makefun/owner.json`.

## Grade locally

From the kit directory:

```sh
node cli/makefun.mjs grade-local --kit . \
  --bot /home/hatch/workspace/make-fun/btc-race-4h-20261201-1000 \
  --driver process
```

Run it twice and compare `result_sha256` — the two runs must match
(determinism check). Docker is not available in this environment, so the
`process` driver is used.

## Determinism

No wall clock, no environment variables, no files outside `/bot`, no
randomness. Every decision comes from the account the harness reports
(cash, position, equity), the batch sequence number, and the count of
filled orders seen so far.
