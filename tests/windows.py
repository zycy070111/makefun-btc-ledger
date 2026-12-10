"""Stress windows built from the practice window: a time-reversed window
(falling-regime test) and block-bootstrap resamples."""
import math
import random

from replay import UNIVERSE


def reversed_steps(steps):
    """The practice window played backwards: same moves, opposite drift."""
    closes = {a: [] for a in UNIVERSE}
    for step in steps:
        for (asset, t, o, h, l, c) in step:
            closes[asset].append(c)
    rev = []
    n = len(steps)
    for i in range(n):
        t = steps[0][0][1] + i * 900000
        step = []
        for a in UNIVERSE:
            cs = closes[a][::-1]
            prev = cs[i - 1] if i > 0 else cs[0]
            cur = cs[i]
            step.append((a, t, prev, max(prev, cur), min(prev, cur), cur))
        rev.append(step)
    return rev


def boot_window(steps, seed, block=24):
    """Resample 6h blocks of the practice window with replacement, jointly
    across assets, preserving intra-block dynamics and cross-asset correlation."""
    closes = {a: [] for a in UNIVERSE}
    for step in steps:
        for (asset, t, o, h, l, c) in step:
            closes[asset].append(c)
    rng = random.Random(seed)
    starts = list(range(0, 288 - block + 1, block))
    chosen = [rng.choice(starts) for _ in range(288 // block)]
    t0 = steps[0][0][1]
    synth = {a: [closes[a][0]] for a in UNIVERSE}
    for s in chosen:
        for a in UNIVERSE:
            cs = closes[a]
            for i in range(s, s + block):
                prev = cs[i - 1] if i > 0 else cs[0]
                r = math.log(cs[i] / prev)
                synth[a].append(int(synth[a][-1] * math.exp(r)))
    out = []
    for i in range(288):
        t = t0 + i * 900000
        step = []
        for a in UNIVERSE:
            cs = synth[a]
            o, c = cs[i], cs[i + 1]
            step.append((a, t, o, max(o, c), min(o, c), c))
        out.append(step)
    return out
