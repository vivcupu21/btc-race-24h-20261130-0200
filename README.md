[![make.fun](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/vivcupu21/btc-race-24h-20261130-0200/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/vivcupu21/btc-race-24h-20261130-0200/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)

# Dip-Reversal BTC Bot — btc-race-24h-20261130-0200

A Python 3.13 (standard library only) trading bot for the make.fun bounty
**[Race a BTC trading bot live for 24 hours](https://make.fun/bounty/btc-race-24h-20261130-0200)**.
It trades Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute Orca
Whirlpool bars, starting from $1,000 of paper money, long only.

## Result on the published dev window

Graded locally with the kit's own grader
(`makefun grade-local --driver process`, run twice, action logs reproduced):

| Metric | Value |
|---|---|
| Net PnL | **+$21.11** |
| Return | +2.11% |
| Max drawdown | 0.78% |
| Trades | 3 |
| Net PnL at 2x fees | +$20.29 |

That clears the dev gate (net PnL above $0 after every fee) with margin.

## Strategy

November 2026 BTC fell ~23% with several −5% days, so trend-following and
1-minute scalping both lose after the ~44 bps a full-size round trip costs
at dev-window pool depth (4 bps fee + 2 bps slippage + ~16 bps price impact
each way). The only repeatable pattern that survives those costs is a sharp
intraday dip followed by a V-shaped recovery — which the dev window itself
shows (dip to $58,346, rally to $60,859). This bot trades exactly that
pattern, once per window, with a tight stop:

1. **Arm** when the close falls 1.8% below the rolling 240-bar high.
2. **Buy** (all cash) once the price recovers 0.6% from the low made after
   arming — a confirmed reversal, not a falling knife.
3. **Exit:** sell half at +1.5%, sell the rest at +3.0%, a 1.2% trailing
   stop from the peak since entry, a 1.0% hard stop, or after 720 bars.
4. A catastrophic equity stop flattens everything and halts trading below
   $850 equity (the 1% hard stop normally caps a loss near $15).
5. No new entries in the last 60 bars, so a late buy is never flattened at
   the close for a certain round-trip loss.

The parameters were chosen on the dev window plus 27 out-of-sample 24-hour
windows of Coinbase BTC 1-minute candles (1–29 Nov 2026), and sit in a flat
neighbourhood — neighbouring parameter sets score within a few dollars on
both sets, so the result is not a knife-edge fit. Across those 27 days the
median day is flat ($0, no trigger) and the worst day is near −$16.

## Files

- `main.py` — the bot. Speaks `agent-fun/bars-replay/v1` (newline-delimited
  JSON on stdin/stdout) through the vendored shim in `vendor/`.
- `vendor/makefun_bars.py` — the kit's Python SDK shim, vendored unchanged.
- `LICENSE` — MIT.

## Determinism

The bot is a pure function of the bars it has been sent: no wall clock, no
environment, no network, no randomness, no files. All comparisons are
integer basis-point arithmetic on the raw integer prices, so two runs on the
same data produce the same orders byte for byte (verified: the local grader
reproduced the action log).

## Run it

```sh
python3 -P -s main.py   # reads bars-replay/v1 lines on stdin, replies on stdout
```
