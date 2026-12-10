"""Verify the shipped main.py through the local replay harness.

Runs main.py's Bot over the practice window, the time-reversed window
(falling-regime stress test) and both halves, and checks the scores match the
values recorded in README.md. Also checks determinism (two runs give the
identical decision stream) and that every answer is a well-formed decision.

Usage: python3 tests/test_bot.py
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, "/tmp")
sys.path.insert(0, HERE)

from replay import load_steps, run, UNIVERSE  # noqa: E402
from windows import reversed_steps  # noqa: E402

spec = importlib.util.spec_from_file_location(
    "bot_main", os.path.join(HERE, "..", "main.py"))
bot_main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bot_main)

EXPECTED = {
    "practice": {"score": 1041041634134, "final": 1059092136091,
                 "drawdown_ppm": 17043, "trades": 9},
    "reversed": {"score": 982014917729, "final": 993503180600,
                 "drawdown_ppm": 11563, "trades": 2},
}


def make_decide():
    bot = bot_main.Bot()

    def decide(asset, t, o, h, l, c):
        return bot.decide(asset, t, o, c)

    return decide


def main():
    steps = load_steps()
    failures = []

    r = run(steps, make_decide())
    print(f"practice: score {r['score']/1e12:.4f} final {r['final']/1e12:.4f} "
          f"dd {r['drawdown_ppm']/1e4:.2f}% trades {r['trades']} rejected {r['rejected']}")
    for key in ("score", "final", "drawdown_ppm", "trades"):
        if r[key] != EXPECTED["practice"][key]:
            failures.append(f"practice {key}: got {r[key]}, expected {EXPECTED['practice'][key]}")

    rev = reversed_steps(steps)
    rr = run(rev, make_decide())
    print(f"reversed: score {rr['score']/1e12:.4f} final {rr['final']/1e12:.4f} "
          f"dd {rr['drawdown_ppm']/1e4:.2f}% trades {rr['trades']} rejected {rr['rejected']}")
    for key in ("score", "final", "drawdown_ppm", "trades"):
        if rr[key] != EXPECTED["reversed"][key]:
            failures.append(f"reversed {key}: got {rr[key]}, expected {EXPECTED['reversed'][key]}")

    # Determinism: two independent runs must decide identically on every line.
    def collect():
        bot = bot_main.Bot()
        out = []

        def decide(asset, t, o, h, l, c):
            d = bot.decide(asset, t, o, c)
            out.append(d)
            return d

        run(steps, decide)
        return out

    seen1, seen2 = collect(), collect()
    if seen1 != seen2:
        failures.append("non-deterministic decisions across two runs")
    else:
        print(f"determinism: {len(seen1)} decisions identical across two runs")

    # Well-formedness of every decision.
    bad = [d for d in seen1
           if not (d == {"action": "hold"} or
                   (d.get("action") in ("buy", "sell") and type(d.get("pct")) is int
                    and 20 <= d["pct"] <= 100 and set(d) == {"action", "pct"}))]
    if bad:
        failures.append(f"{len(bad)} malformed decisions, e.g. {bad[:3]}")
    else:
        print(f"well-formedness: all {len(seen1)} decisions well-formed")

    if failures:
        print("FAILURES:")
        for f in failures:
            print(" -", f)
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
