"""Local replay harness for the BTC ledger competition.

Mirrors sim/btc-ledger/ledger.ts exactly (integer arithmetic, no floats):
- btcQuotedCandle: o = floor(o_a * 10^12 / o_btc), c = floor(c_a * 10^12 / c_btc),
  h = max(o, c, floor(h_a * 10^12 / l_btc)), l = min(o, c, floor(l_a * 10^12 / h_btc))
- LedgerEngine: fills, fees, equity curve, score = floor(F * keep_num / keep_den).

Usage:
    python3 replay.py <strategy-module> [params...]
The strategy module must expose decide(asset, t, o, h, l, c) -> dict
and reset() to clear per-run state. The harness calls decide once per line,
in the same order the grader does, and compares nothing else.

Validate: python3 replay.py strategies/momentum.py  -> must match grade-local
momentum: score 620892344722, final 787967223127, dd 212032 ppm, trades 440.
"""
import gzip
import json
import os
import sys

KIT = os.path.expanduser(
    "~/workspace/makefun/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-kit"
)
PBTC = 10 ** 12
START = PBTC
FEE_NUM = 9970
FEE_DEN = 10000
STEP_MS = 15 * 60_000
UNIVERSE = ["ETH", "SOL", "RAY"]


def load_steps(kit=KIT):
    """Return list of steps; each step is a list of (asset, t, o, h, l, c) in pBTC."""
    def load(asset):
        out = {}
        with gzip.open(os.path.join(kit, "dataset", "candles", f"{asset}.ndjson.gz"), "rt") as f:
            for line in f:
                d = json.loads(line)
                out[d["t"]] = (int(d["o"]), int(d["h"]), int(d["l"]), int(d["c"]))
        return out

    btc = load("BTC")
    assets = {a: load(a) for a in UNIVERSE}
    steps = []
    times = sorted(btc)
    for t in times:
        bo, bh, bl, bc = btc[t]
        step = []
        for asset in UNIVERSE:
            if t not in assets[asset]:
                continue
            ao, ah, al, ac = assets[asset][t]
            o = (ao * PBTC) // bo
            c = (ac * PBTC) // bc
            h = max(o, c, (ah * PBTC) // bl)
            l = min(o, c, (al * PBTC) // bh)
            step.append((asset, t, o, h, l, c))
        steps.append(step)
    return steps


def value(qty, price):
    return (qty * price) // PBTC


def after_fee(x):
    return (x * FEE_NUM) // FEE_DEN


def run(steps, decide):
    """decide(asset, t, o, h, l, c) -> {'action':'hold'} | {'action':'buy'|'sell','pct':N}.
    Returns dict with score, final, drawdown_ppm, trades, fees, rejected, curve."""
    btc = START
    qty = {a: 0 for a in UNIVERSE}
    latest = {a: 0 for a in UNIVERSE}
    pending = []  # (asset, side, amount, step)
    curve = [START]
    trades = 0
    fees = 0
    rejected = 0
    log = []

    def equity():
        e = btc
        for a in UNIVERSE:
            if qty[a] > 0:
                e += value(qty[a], latest[a])
        return e

    last = len(steps) - 1
    for k, step in enumerate(steps):
        # fills first, in pending order
        opens = {cd[0]: cd[2] for cd in step}
        new_pending = []
        for (asset, side, amount, decided) in pending:
            open_ = opens.get(asset)
            if open_ is None:
                log.append((k, asset, "rejected", "no_candle"))
                rejected += 1
                continue
            if side == "buy":
                q = (after_fee(amount) * PBTC) // open_
                if q == 0:
                    log.append((k, asset, "rejected", "zero_qty"))
                    rejected += 1
                    continue
                btc -= amount
                qty[asset] += q
                fees += amount - after_fee(amount)
                log.append((k, asset, "fill", "buy", open_, q, amount))
            else:
                gross = value(amount, open_)
                got = after_fee(gross)
                btc += got
                qty[asset] -= amount
                fees += gross - got
                log.append((k, asset, "fill", "sell", open_, amount, got))
            trades += 1
        pending = new_pending
        for (asset, t, o, h, l, c) in step:
            latest[asset] = c
            d = decide(asset, t, o, h, l, c)
            if not isinstance(d, dict) or d.get("action") == "hold":
                log.append((k, asset, "hold"))
                continue
            action = d.get("action")
            pct = d.get("pct")
            if action not in ("buy", "sell") or type(pct) is not int or not (20 <= pct <= 100):
                log.append((k, asset, "rejected", "malformed"))
                rejected += 1
                continue
            if k == last:
                log.append((k, asset, "rejected", "after_end"))
                rejected += 1
                continue
            want = (equity() * pct) // 100
            if action == "buy":
                waiting = sum(p[2] for p in pending if p[1] == "buy")
                if want > btc - waiting:
                    log.append((k, asset, "rejected", "insufficient_btc"))
                    rejected += 1
                    continue
                pending.append((asset, "buy", want, k))
            else:
                selling = sum(p[2] for p in pending if p[1] == "sell" and p[0] == asset)
                left = qty[asset] - selling
                if left <= 0:
                    log.append((k, asset, "rejected", "no_position"))
                    rejected += 1
                    continue
                q = (want * PBTC) // c
                if q == 0:
                    log.append((k, asset, "rejected", "zero_qty"))
                    rejected += 1
                    continue
                pending.append((asset, "sell", min(q, left), k))
        curve.append(equity())
    for (asset, side, amount, decided) in pending:
        log.append((last, asset, "rejected", "after_end"))
        rejected += 1
    for a in UNIVERSE:
        q = qty[a]
        if q == 0:
            continue
        gross = value(q, latest[a])
        got = after_fee(gross)
        btc += got
        fees += gross - got
        qty[a] = 0
        log.append((last, a, "close", latest[a], q, got))
    curve.append(btc)
    # score
    peak = curve[0]
    num, den = 1, 1
    for e in curve:
        if e > peak:
            peak = e
        if e * den < num * peak:
            num, den = e, peak
    final = curve[-1]
    score = (final * num) // den
    dd_ppm = ((den - num) * 1_000_000) // den
    return {
        "score": score,
        "final": final,
        "drawdown_ppm": dd_ppm,
        "trades": trades,
        "fees": fees,
        "rejected": rejected,
        "curve": curve,
        "log": log,
    }


def main():
    import importlib.util
    path = sys.argv[1]
    spec = importlib.util.spec_from_file_location("strat", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    steps = load_steps()
    if hasattr(mod, "reset"):
        mod.reset()
    r = run(steps, mod.decide)
    print(f"score_pbtc: {r['score']} = {r['score']/1e12:.6f} BTC")
    print(f"final_pbtc: {r['final']} = {r['final']/1e12:.6f} BTC")
    print(f"drawdown_ppm: {r['drawdown_ppm']} = {r['drawdown_ppm']/1e4:.3f}%")
    print(f"trades: {r['trades']}  rejected: {r['rejected']}  fees: {r['fees']/1e12:.6f} BTC")
    return r


if __name__ == "__main__":
    main()
