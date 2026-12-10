# BTC Ledger trend bot

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/zycy070111/makefun-btc-ledger/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/zycy070111/makefun-btc-ledger/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A trend-following bot for the make.fun competition **"BTC Ledger: Trade 14
Assets, Keep the Most BTC"** (`u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4`).
It starts with 1 BTC of paper money and trades ETH, SOL and RAY against BTC
on 15-minute candles, scored on final BTC × (1 − worst drawdown).

- Entrypoint: `main.py` (Python 3.13 standard library only, one file).
- How it decides: see [STRATEGY.md](STRATEGY.md).
- License: MIT ([LICENSE](LICENSE)).

## Practice-window results (local replay, exact integer engine)

| window | score (BTC) | final BTC | worst drawdown | trades |
|---|---|---|---|---|
| practice 2026-12-01–04 | **1.0410** | 1.0591 | 1.70% | 9 |
| practice, time-reversed | 0.9820 | 0.9935 | 1.16% | 2 |

Baselines on the same window: hold 1.0000 (0 trades, not prize-eligible),
momentum 0.6209 (440 trades, 0.232 BTC of fees).

## Running it

```sh
python3 main.py < candles.ndjson   # one JSON candle per line on stdin,
                                   # one JSON decision per line on stdout
```

## Verifying it

`tests/` holds a local replay harness that mirrors the grader's ledger engine
exactly (integer pBTC arithmetic) plus stress windows:

```sh
python3 tests/test_bot.py
```

It checks the practice and time-reversed scores above, that two runs give
byte-identical decisions, and that every answer is a well-formed decision.
The harness was validated against the kit's `grade-local`: it reproduces the
momentum baseline's official result exactly (score 620892344722 pBTC, final
787967223127 pBTC, drawdown 212032 ppm, 440 trades).

## Design summary

Multi-window trend following with drawdown control: buy 40% of holdings when
an asset's 6-hour and 12-hour returns are both positive, add 20% to a winner
up 3%, exit everything when the 6-hour trend breaks (−1.5%), on a sharp
2-hour drop, 2.5% below entry, or 3% below the peak since entry; a
portfolio-wide 4% drawdown brake sells everything and pauses entries for
6 hours. Rare, deliberate trades (9 on the practice window) — the 0.3% fee
per trade punishes churn.

---

<sub>Entered on [make.fun](https://make.fun/?ref=6syxhnzg&utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards</sub>
