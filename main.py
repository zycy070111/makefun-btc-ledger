# BTC Ledger trend bot
#
# A trend-following bot for the make.fun "BTC Ledger: Trade 14 Assets, Keep the
# Most BTC" competition (agent-fun/btc-ledger/v1). Python 3.13 standard library
# only, one file, deterministic: the same candles always give the same answers.
#
# Protocol: read one JSON candle line per 15-minute step on stdin
#   {"asset":"ETH","t":<close ms>,"open":"...","high":"...","low":"...","close":"...","volume":"0"}
# (prices are decimal integer strings in pBTC per whole unit), and answer each
# line with exactly one JSON line before the next is sent:
#   {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
# N is a whole percent of total holdings, 20 to 100. Read until EOF, then exit.
#
# How it decides (full write-up in STRATEGY.md): per asset it follows the
# 6-hour and 12-hour log-returns. It buys 40% of total holdings when both are
# positive and the 2-hour return is not sharply down, adds 20% more to a winner
# that is up 3% while the 6-hour trend is still positive, and sells everything
# when the 6-hour trend turns down 1.5%, the 2-hour return drops 1.5%, the
# position falls 2.5% below its average entry, or the close falls 3% below the
# peak since entry. A portfolio drawdown brake sells everything if total
# holdings fall 4% below their peak and blocks new entries for 6 hours. No new
# entries in the last 8 steps of the window.
#
# The bot mirrors the replay's ledger exactly (integer pBTC arithmetic) so it
# never issues an order the replay would reject: it tracks its BTC balance,
# positions, average entry prices and pending orders, applying each fill at the
# next candle's open (0.3% fee) exactly as the grader does. A pending order is
# resolved when the asset's next line arrives: if that line closes exactly one
# step after the order, the order filled at its open; if it closes later, the
# asset had no candle at the next step and the order was rejected.

import json
import math
import sys

PBTC = 10 ** 12
STEP_MS = 15 * 60_000
UNIVERSE = ("ETH", "SOL", "RAY")

# --- Strategy parameters (tuned only on the practice window, kept few and
# smooth; see STRATEGY.md for the reasoning and the sweep summary). ---
W_SHORT = 8    # 2 hours of 15-minute candles
W_MED = 24     # 6 hours
W_LONG = 48    # 12 hours
E_SHORT = -0.004   # entry: 2h log-return must be above this
E_MED = 0.0        # entry: 6h log-return must be above this
E_LONG = 0.0       # entry: 12h log-return must be above this
X_MED = -0.015     # exit: 6h log-return below this -> sell all
X_SHORT = -0.015   # exit: 2h log-return below this -> sell all
STOP = 0.025       # exit: position 2.5% below average entry -> sell all
TRAIL = 0.03       # exit: close 3% below peak since entry -> sell all
SIZE = 40          # entry size, % of total holdings
MAX_INVEST = 0.90  # cap on the fraction of holdings in positions
ADD_SIZE = 20      # pyramid add size, % of total holdings
ADD_GAIN = 0.03    # pyramid: add only when the position is up this much
ADD_CAP = 0.80     # pyramid: only while the position is below this of holdings
DD_MAX = 0.04      # drawdown brake: sell all when holdings fall this far off peak
COOLDOWN = 24      # steps of no new entries after the brake fires (6 hours)
NO_ENTRY_AFTER = 280  # step index after which no new entries (last 8 steps)


def after_fee(x):
    return (x * 9970) // 10000


def value(qty, price):
    return (qty * price) // PBTC


class Bot:
    """One bot run: the strategy plus an exact mirror of its own ledger."""

    def __init__(self):
        self.btc = PBTC
        self.qty = {a: 0 for a in UNIVERSE}
        self.latest = {a: 0 for a in UNIVERSE}
        self.closes = {a: [] for a in UNIVERSE}
        self.pending = {a: None for a in UNIVERSE}  # (side, amount, t)
        self.cost = {a: 0 for a in UNIVERSE}        # pBTC spent (after fee) on the open position
        self.entry_price = {a: 0 for a in UNIVERSE}
        self.peak_since_entry = {a: 0 for a in UNIVERSE}
        self.peak_equity = PBTC
        self.cool_until = -1
        self.step = -1
        self.last_t = None

    def equity(self):
        e = self.btc
        for a in UNIVERSE:
            if self.qty[a] > 0:
                e += value(self.qty[a], self.latest[a])
        return e

    def invested_frac(self):
        e = self.equity()
        inv = 0
        for a in UNIVERSE:
            if self.qty[a] > 0:
                inv += value(self.qty[a], self.latest[a])
        return inv / e if e else 0.0

    def _apply_fill(self, asset, t, open_):
        """Resolve the pending order for this asset at this line's open."""
        pend = self.pending[asset]
        if pend is None:
            return
        side, amount, pt = pend
        if t == pt + STEP_MS:
            if side == "buy":
                self.btc -= amount
                q = (after_fee(amount) * PBTC) // open_
                self.qty[asset] += q
                self.cost[asset] += after_fee(amount)
                self.entry_price[asset] = (self.cost[asset] * PBTC) // self.qty[asset]
                self.peak_since_entry[asset] = max(self.peak_since_entry[asset], open_)
            else:
                gross = value(amount, open_)
                self.btc += after_fee(gross)
                self.qty[asset] -= amount
                if self.qty[asset] == 0:
                    self.entry_price[asset] = 0
                    self.peak_since_entry[asset] = 0
                    self.cost[asset] = 0
        # else: this line closes later than the next step, so the asset had no
        # candle at the next step and the order was rejected; nothing changes.
        self.pending[asset] = None

    def _logret(self, asset, n):
        cs = self.closes[asset]
        if len(cs) <= n:
            return None
        return math.log(cs[-1] / cs[-1 - n])

    def decide(self, asset, t, open_, close):
        if self.last_t is None or t != self.last_t:
            self.step += 1
            self.last_t = t
        self._apply_fill(asset, t, open_)
        self.latest[asset] = close
        self.closes[asset].append(close)
        if self.qty[asset] > 0 and close > self.peak_since_entry[asset]:
            self.peak_since_entry[asset] = close
        eq = self.equity()
        if eq > self.peak_equity:
            self.peak_equity = eq

        # Portfolio drawdown brake: sell everything, then stay out for a while.
        if eq < self.peak_equity * (1 - DD_MAX):
            if self.qty[asset] > 0 and self.pending[asset] is None:
                self.pending[asset] = ("sell", self.qty[asset], t)
                self.cool_until = self.step + COOLDOWN
                return {"action": "sell", "pct": 100}
            return {"action": "hold"}

        r_s = self._logret(asset, W_SHORT)
        r_m = self._logret(asset, W_MED)
        r_l = self._logret(asset, W_LONG)
        if r_m is None or r_l is None:
            return {"action": "hold"}  # still in warmup: not enough history

        holding = self.qty[asset] > 0
        if holding and self.pending[asset] is None:
            pos_ret = close / self.entry_price[asset] - 1.0 if self.entry_price[asset] else 0.0
            trail_dd = 1.0 - close / self.peak_since_entry[asset] if self.peak_since_entry[asset] else 0.0
            if r_m < X_MED or r_s < X_SHORT or pos_ret < -STOP or trail_dd > TRAIL:
                self.pending[asset] = ("sell", self.qty[asset], t)
                return {"action": "sell", "pct": 100}
            # Pyramiding: add to a winner while the 6-hour trend is still up.
            if pos_ret > ADD_GAIN and r_m > E_MED:
                pos_val = value(self.qty[asset], self.latest[asset])
                if (pos_val < ADD_CAP * eq and self.step < NO_ENTRY_AFTER
                        and self.step >= self.cool_until
                        and self.invested_frac() + ADD_SIZE / 100.0 <= MAX_INVEST + 1e-9):
                    spend = (eq * ADD_SIZE) // 100
                    waiting = sum(v[1] for v in self.pending.values()
                                  if v is not None and v[0] == "buy")
                    if spend <= self.btc - waiting - eq // 100:
                        self.pending[asset] = ("buy", spend, t)
                        return {"action": "buy", "pct": ADD_SIZE}
            return {"action": "hold"}

        if not holding and self.pending[asset] is None:
            if self.step >= NO_ENTRY_AFTER or self.step < self.cool_until:
                return {"action": "hold"}
            if r_m > E_MED and r_l > E_LONG and r_s > E_SHORT:
                if self.invested_frac() + SIZE / 100.0 > MAX_INVEST + 1e-9:
                    return {"action": "hold"}
                spend = (eq * SIZE) // 100
                waiting = sum(v[1] for v in self.pending.values()
                              if v is not None and v[0] == "buy")
                # Keep a 1% of equity safety margin so the replay never
                # rejects a buy for insufficient funds.
                if spend > self.btc - waiting - eq // 100:
                    return {"action": "hold"}
                self.pending[asset] = ("buy", spend, t)
                return {"action": "buy", "pct": SIZE}
        return {"action": "hold"}


def parse_line(line):
    """Parse one candle line; return (asset, t, open, close) or None."""
    try:
        c = json.loads(line)
    except ValueError:
        return None
    if not isinstance(c, dict):
        return None
    asset, t, open_, close = c.get("asset"), c.get("t"), c.get("open"), c.get("close")
    if asset not in UNIVERSE or type(t) is not int:
        return None
    if not (isinstance(open_, str) and open_.isdigit() and isinstance(close, str) and close.isdigit()):
        return None
    if len(open_) > 20 or len(close) > 20:
        return None
    return asset, t, int(open_), int(close)


def main():
    bot = Bot()
    out = sys.stdout
    src = sys.stdin.buffer
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        parsed = parse_line(line)
        if parsed is None:
            decision = {"action": "hold"}
        else:
            asset, t, open_, close = parsed
            decision = bot.decide(asset, t, open_, close)
        out.write(json.dumps(decision, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
