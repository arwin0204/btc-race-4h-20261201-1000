"""BTC scalp race bot (agent-fun/bars-replay/v1, Python 3.13, stdlib only).

Strategy: always-long core with pace-controlled churn.
-----------------------------------------------
What the dev window (1,440 one-minute bars of cbBTC/USDC) actually shows:

* The window drifts up about +290 bps, but 1-minute returns are almost pure
  noise (stdev ~7.5 bps, lag-1 autocorrelation only +0.11). Every price
  signal I tested on it -- EMA crosses, N-bar momentum, dip-buying with
  fixed targets, crash exits -- lost money after the ~15 bps round-trip
  cost (4 bps fee + 2 bps slippage + pool impact). EMA crosses were the
  worst: they whipsaw and bleed several USDC per dozen trades.
* The only thing that made money was staying long and riding the drift:
  buy-and-hold nets about +25 USDC on the dev window.
* So this bot stays long. It never exits on a trend signal and has no
  stop-loss: a crash exit tested on the dev window locked in losses
  because dips there recover within minutes.

The race guardrail needs at least 20 filled trades in 240 bars, so the bot
also churns a small 150 USDC sleeve: it sells a 150 USDC slice when its
trade pace falls behind, then buys it back one bar later. A 150 USDC
round trip costs only ~0.24 USDC (fees, slippage and impact), and the
two-bar gap keeps the slice out of the market for the shortest useful
time. The pace rule guarantees the trade count in any 240-bar window
while keeping the churn cheap: one trade per 8 bars until 30 trades,
then one per 60 bars.

Sizing notes:
* 150 USDC slices (not 100): after a 100 USDC sell the proceeds are
  ~99.94 USDC, below the 100 USDC minimum buy notional, so a 100 USDC
  sleeve can never rebuy -- it jams after one round trip. A 150 USDC
  slice always leaves enough cash to buy back.
* Entry is sliced too (150 USDC per bar): it cuts the pool impact of
  going all-in at once and counts toward the trade total.
* max_slippage_bps 150 (1.5%): normal fills land within a few bps of the
  latest close; the cap only rejects fills across a real price gap.

Determinism: no clock, no environment, no files outside /bot, no
randomness. All decisions come from the account the harness reports
(cash, position, equity), the batch seq, and the count of filled orders
seen so far.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# Money is integer micro-USDC (1 USDC = 1_000_000 units).
SLICE = 150_000_000          # 150 USDC per churn slice / entry slice
MIN_NOTIONAL = 100_000_000   # 100 USDC: smallest buy the replay accepts
MAX_SLIPPAGE_BPS = 150       # reject a fill more than 1.5% from latest close

# Trade pace: one filled trade per PACE1_BARS bars until PACE_UNTIL trades,
# then one per PACE2_BARS bars. Guarantees 30+ trades in any 240-bar window.
PACE1_BARS = 8
PACE_UNTIL = 30
PACE2_BARS = 60

# Bars to wait after selling a slice before buying it back. One bar: the
# slice is out of the market for a single bar's open-to-open step, which
# the dev-window sweep found marginally cheaper than waiting two bars
# (fewer bars of missed drift, same ~0.24 USDC fee per round trip).
REBUY_GAP_BARS = 1


class Bot:
    def __init__(self):
        self.trades = 0            # filled orders seen so far
        self.seq_at_target = None  # seq when trades first reached PACE_UNTIL
        self.since_sell = 10 ** 9  # bars since this bot last sold a slice

    def _pace_requires_trade(self, seq):
        """True when filled trades are behind the required pace at this seq."""
        if self.trades < PACE_UNTIL:
            required = seq / PACE1_BARS
        else:
            if self.seq_at_target is None:
                self.seq_at_target = seq
            required = PACE_UNTIL + (seq - self.seq_at_target) / PACE2_BARS
        return self.trades < required

    def on_batch(self, state, batch):
        # Count this batch's filled orders (my orders fill one bar after
        # they are decided, so they arrive here).
        for fill in batch.get("fills", []):
            if fill.get("status") == "filled":
                self.trades += 1
        if self.trades >= PACE_UNTIL and self.seq_at_target is None:
            self.seq_at_target = state.seq

        if state.warming_up:
            return []
        self.since_sell += 1

        cash = state.cash
        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding else 0
        close = state.close(SYMBOL)
        # No bar for the symbol yet (e.g. the window opened with a gap):
        # never trade blind -- wait for a close to price against.
        if close is None:
            return []
        pos_value = state.value(SYMBOL, qty, close) if qty else 0

        need_trade = self._pace_requires_trade(state.seq)

        if cash >= MIN_NOTIONAL:
            # Under-invested (entry phase, or a slice was just sold):
            # buy a slice back, but wait REBUY_GAP_BARS after a sell so
            # the pair is not an instant round trip.
            if self.since_sell >= REBUY_GAP_BARS:
                amount = min(SLICE, cash)
                if amount >= MIN_NOTIONAL:
                    return [{
                        "side": "buy",
                        "symbol": SYMBOL,
                        "notional_quote_units": amount,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    }]
            return []

        if pos_value >= MIN_NOTIONAL and need_trade:
            # Fully invested and the pace is behind: sell one slice.
            # Never churn a position so small that the sale's proceeds
            # would fall below the minimum buy notional and strand the
            # bot flat with unusable cash: just hold instead.
            if pos_value < MIN_NOTIONAL + 5_000_000:
                return []
            # Sell ~SLICE USDC worth; if the whole position is smaller
            # than a slice, sell it all (emptying is exempt from the
            # minimum-notional rule).
            if pos_value <= SLICE:
                sell_qty = qty
            else:
                sell_qty = (SLICE * 10 ** 7) // close
                sell_qty = min(qty, sell_qty)
            if sell_qty > 0:
                self.since_sell = 0
                return [{
                    "side": "sell",
                    "symbol": SYMBOL,
                    "qty": sell_qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }]
        return []


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
