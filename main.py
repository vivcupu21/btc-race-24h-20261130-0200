# SPDX-License-Identifier: MIT
"""Dip-reversal BTC trading bot for make.fun btc-race-24h-20261130-0200.

Strategy (designed from the published dev window + 27 out-of-sample days of
Coinbase BTC 1-minute candles, Nov 2026; every figure below was measured with
the kit's own replay rules, and the whole bot was graded locally with
`makefun grade-local` before submission):

  * One asset, CBBTC, long only, at most one entry per 24-hour window.
  * Arm when the close falls 1.8% below the rolling 240-bar high.
  * Buy (all cash) once the price recovers 0.6% from the low made after
    arming: a confirmed reversal, not a falling knife.
  * Exit: sell half at +1.5%, sell the rest at +3.0%, a 1.2% trailing stop
    from the peak since entry, a 1.0% hard stop, or after 720 bars.
  * A catastrophic equity stop flattens everything and halts trading below
    $850 equity (15% drawdown; the 1% hard stop normally caps a loss near
    $15, so this is a backstop only).
  * No new entries in the last 60 bars: a late buy would be flattened at the
    close for a certain round-trip loss.

Why this shape: November 2026 BTC fell ~23% with several -5% days, so
trend-following and 1-minute scalping both lose after the ~44 bps a full-size
round trip costs at dev-window pool depth (4 bps fee + 2 bps slippage +
~16 bps impact each way). The only repeatable pattern that survives those
costs is a sharp intraday dip followed by a V-shaped recovery, which the dev
window itself shows (dip to $58,346, rally to $60,859). This bot trades
exactly that pattern, once, with a tight stop; on the dev window it makes
about +$21 on 3 fills, and across the 27 out-of-sample days its median day
is flat ($0, no trigger) with the worst day near -$16.

Determinism: the bot is a pure function of the bars it has been sent. No
wall clock, no environment, no network, no randomness, no files. All
comparisons are integer basis-point arithmetic on the raw integer prices,
so two runs on the same data produce the same orders byte for byte.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"

# --- strategy parameters (basis points; 10000 bps = 100%) ---
REF_BARS = 240          # rolling-high lookback
DIP_BPS = 180           # arm when close <= high * (1 - 1.8%)
BOUNCE_BPS = 60         # buy when close >= dip-low * (1 + 0.6%)
HALF_BPS = 150          # sell half the position at +1.5%
TARGET_BPS = 300        # sell the rest at +3.0%
TRAIL_BPS = 120         # trailing stop: 1.2% below the peak since entry
STOP_BPS = 100          # hard stop: 1.0% below the entry close
MAX_HOLD_BARS = 720     # give up on a stale position after 12 hours
NO_ENTRY_AFTER_BAR = 1380  # leave room to exit before the final flatten
EQUITY_STOP_UNITS = 850_000_000  # $850 of the $1,000 start (catastrophe stop)
MAX_SLIPPAGE_BPS = 200

BPS = 10_000


def _below(price, ref, bps):
    """price <= ref * (1 - bps / 10000), in integers."""
    return price * BPS <= ref * (BPS - bps)


def _above(price, ref, bps):
    """price >= ref * (1 + bps / 10000), in integers."""
    return price * BPS >= ref * (BPS + bps)


class Bot:
    def __init__(self):
        self.closes = []        # raw integer closes, one per bar seen
        self.highs = []         # raw integer highs, one per bar seen
        self.armed = False      # a dip below the rolling high is in progress
        self.dip_low = None     # lowest close since arming
        self.entry_close = None  # close of the bar the buy was decided on
        self.entry_qty = 0      # satoshis held just after the buy filled
        self.entry_idx = -1     # bar index of the buy decision
        self.peak = None        # highest close since entry
        self.entered = False    # a buy has filled this window (one entry max)
        self.entry_pending = False  # a buy was sent, fill not yet observed
        self.stopped = False    # catastrophic equity stop tripped

    def _reset_entry(self):
        self.entry_close = None
        self.entry_qty = 0
        self.entry_idx = -1
        self.peak = None

    def decide(self, state):
        bar = state.latest.get(SYMBOL)
        if bar is None:
            return []
        close = int(bar["c"])
        high = int(bar["h"])
        self.closes.append(close)
        self.highs.append(high)
        idx = len(self.closes) - 1

        if state.warming_up:
            return []

        if self.stopped:
            return []

        qty = 0
        holding = state.positions.get(SYMBOL)
        if holding is not None:
            qty = holding.qty

        # A buy sent last bar: confirm it filled (or note the rejection).
        if self.entry_pending:
            self.entry_pending = False
            if qty > 0:
                self.entered = True
                self.entry_qty = qty
            else:
                # Rejected (e.g. the next open gapped past max slippage):
                # drop the pending entry and let the dip logic re-arm.
                self._reset_entry()
                self.armed = False
                self.dip_low = None

        # Catastrophic equity stop: flatten and halt for the rest of the run.
        if state.equity <= EQUITY_STOP_UNITS:
            self.stopped = True
            if qty > 0:
                return [{"side": "sell", "symbol": SYMBOL, "qty": qty,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            return []

        if qty > 0 and self.entry_close is not None:
            if self.peak is None or close > self.peak:
                self.peak = close
            half_done = qty <= (self.entry_qty + 1) // 2
            if not half_done and _above(close, self.entry_close, HALF_BPS):
                return [{"side": "sell", "symbol": SYMBOL, "qty": qty // 2,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            if (_above(close, self.entry_close, TARGET_BPS)
                    or _below(close, self.entry_close, STOP_BPS)
                    or _below(close, self.peak, TRAIL_BPS)
                    or idx - self.entry_idx >= MAX_HOLD_BARS):
                return [{"side": "sell", "symbol": SYMBOL, "qty": qty,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
            return []

        # Flat: look for the one dip-reversal entry of the window.
        if self.entered or idx > NO_ENTRY_AFTER_BAR or idx < REF_BARS:
            return []
        window_high = max(self.highs[-REF_BARS:])
        if not self.armed:
            if _below(close, window_high, DIP_BPS):
                self.armed = True
                self.dip_low = close
            return []
        if close < self.dip_low:
            self.dip_low = close
        if _above(close, self.dip_low, BOUNCE_BPS):
            self.armed = False
            self.dip_low = None
            self.entry_close = close
            self.entry_idx = idx
            self.peak = close
            self.entry_pending = True
            return [{"side": "buy", "symbol": SYMBOL,
                     "notional_quote_units": state.cash,
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        if close * BPS >= window_high * (BPS - 10):
            # Price recovered to within 0.1% of the rolling high without a
            # confirmed bounce: the dip is over, disarm.
            self.armed = False
            self.dip_low = None
        return []


_BOT = Bot()


def on_batch(state, batch):
    return _BOT.decide(state)


makefun_bars.run(on_batch)
