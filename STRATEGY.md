# Strategy: multi-window trend following with drawdown control

## Idea in one paragraph

ETH, SOL and RAY quoted in BTC drift slowly and are noisy at the 15-minute
scale (the 15-minute log-returns have slightly *negative* lag-1
autocorrelation, so chasing single candles loses to the 0.3% fee). This bot
therefore trades only slow, multi-hour trends: it buys when an asset's 6-hour
and 12-hour returns are both positive, holds through ordinary pullbacks, adds
to a winner, and gets out when the trend breaks, when the position falls
meaningfully below its entry, or when the whole portfolio draws down. It
trades rarely — 9 filled trades on the practice window — because every round
trip costs 0.6% in fees and the score multiplies final BTC by one minus the
worst drawdown, so fees and drawdowns are as important as gains.

## Signals

Per asset, from its closes only (log-returns, so the scale of the price does
not matter):

- `r2` = log-return over the last 8 candles (2 hours)
- `r6` = log-return over the last 24 candles (6 hours)
- `r12` = log-return over the last 48 candles (12 hours)

No volume is used (it is always 0 in this competition). No cross-asset signal
is used: the three assets are 0.5–0.78 correlated, so a pack-average filter
was tried and changed nothing — entries already coincide with pack uptrends.

## Rules

**Entry** (asset not held, no order pending, at least 49 closes seen, step
< 280, not in a post-brake cooldown): buy **40% of total holdings** when
`r6 > 0`, `r12 > 0` and `r2 > -0.4%`. Total invested is capped at 90% of
holdings, so at most two full-size positions are open at once. The 12-hour
warmup means the bot sits out the first 12 hours of the window; in the
practice window the market was flat then, so this cost nothing.

**Pyramiding** (asset held, no order pending): if the position is up more
than 3% from its average entry price and `r6` is still positive, buy **20%**
more, while the position stays below 80% of holdings and total invested stays
below 90%.

**Exit** (asset held, no order pending): sell **100%** when any of these
fires — `r6 < -1.5%` (the 6-hour trend broke), `r2 < -1.5%` (a sharp 2-hour
drop), the position is 2.5% below its average entry price, or the close is
3% below the highest close since entry (trailing stop). Exits are deliberately
slow: faster exits were tried and lost money to whipsaw (each false exit
costs 0.6% round-trip plus the re-entry).

**Portfolio drawdown brake**: total holdings are tracked against their peak;
if they fall 4% below the peak, the bot sells every position and blocks new
entries for 24 steps (6 hours). This never fired on the practice window — it
is insurance for a real reversal in the final window.

**End of window**: no new entries from step 280 on (the last 8 steps), so a
position is never opened that can only be closed by the forced end-of-window
sale.

## Ledger mirror

The bot keeps an exact mirror of its own ledger in integer pBTC arithmetic
(the same formulas the grader uses): BTC balance, quantities, average entry
prices (cost basis after fee), latest closes and pending orders. A pending
order is resolved when the asset's next line arrives — if that line closes
exactly one step after the order, the order filled at its open with the 0.3%
fee; if it closes later, the asset had no candle at the next step and the
order was rejected. Buys are only issued when the mirrored BTC balance, less
pending buys and a 1% safety margin, covers the spend, so the replay never
rejects an order for insufficient funds. On the practice window the bot had
**0 rejected orders**.

## What was tried and rejected

- **One-candle momentum** (the baseline): 440 trades, 0.232 BTC of fees,
  practice score 0.6209. Single candles mean-revert; chasing them is the
  worst thing to do here.
- **Strict entries** (6h return > 2%): safer in a falling market (0.9909 on
  a time-reversed window) but sits in cash too long and scores only 1.0196 on
  practice.
- **Faster exits** (6h < -0.6%, 2h < -0.8%): many more trades, practice
  1.015, reversed 0.935 — whipsaw.
- **Volatility-normalised entry thresholds, pack-average regime filter,
  relative-strength ranking, size scaled by signal strength**: no
  improvement over the simple rules above (differences within ±0.01), so they
  were left out. Fewer parameters, less to overfit.
- **Bigger sizes (50%)**: effectively one asset only, fragile; 40% was best.

## Results (local replay, exact integer engine — see `tests/`)

| window | score | final BTC | worst drawdown | trades |
|---|---|---|---|---|
| practice 2026-12-01–04 | **1.0410** | 1.0591 | 1.70% | 9 |
| practice, time-reversed (falling market) | 0.9820 | 0.9935 | 1.16% | 2 |
| practice, first half | 0.9754 | — | — | — |
| practice, second half | 1.0535 | — | — | — |
| 20 block-bootstrap resamples (6h blocks) | mean 1.0202, median 1.0113, min 0.9501 | — | — | — |

Baselines on the same practice window: hold 1.0000 (0 trades, not
prize-eligible), momentum 0.6209 (440 trades). Buy-and-hold ETH scores
1.0689 on practice but only 0.8166 on the reversed window; this bot gives up
some upside in a rising market to keep most of its capital in a falling one.

## Determinism

No randomness, no clock, no network, no floating-point state that depends on
the run: the only floats are log-returns computed from the same integer
closes, and every decision is a threshold comparison on them. Two runs over
the practice window produce byte-identical decision streams (864 lines).
