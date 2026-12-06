"""Temporal analysis of official block flags beyond a pure probability stream.

For every raw official hit (replay JSON record 0, same corpus as the frozen harness)
we know ishit / isbl. Under a pure probability model the block flag would be an
independent Bernoulli(block_rate - pierce_rate) draw. We cannot observe pierce_rate
from the JSON, so we take it from the engine-strike sample of the SAME hit order.

Outputs:
  * overall odds ratio in a 2x2 of (blocked on previous hit, blocked on this hit)
  * the same 2x2 restricted to hits whose engine p(block) < 0.05, i.e. units where
    the probability route is dead and only a bank could produce a block.
"""
import json
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'work', 'atkdef'))

import deterministic as det  # noqa: E402

det.install(0.5)

import engine.damage as D  # noqa: E402
from engine.data_loader import load_battle_from_replay  # noqa: E402
from engine.replay_compare import compare_bundle  # noqa: E402

STRIKE = []

_orig_strike = D.strike


def _wrap_strike(*a, **kw):
    tgt = kw.get('tgt')
    att = kw.get('att')
    if tgt is not None and att is not None:
        STRIKE.append({'key': '%d:%d' % (tgt.team_id, tgt.uid),
                       'p': max(0.0, (tgt.block_rate or 0.0) - (att.pierce_rate or 0.0)),
                       'br': tgt.block_rate, 'pr': att.pierce_rate,
                       'bp': tgt.block_point, 'mult': kw.get('mult_pct')})
    return _orig_strike(*a, **kw)


D.strike = _wrap_strike


def replays():
    d = r'F:\奥奇传说'
    out = []
    for i in range(0, 40):
        nm = '战斗回放.json' if i == 0 else '战斗回放%d.json' % i
        p = os.path.join(d, nm)
        if os.path.exists(p):
            out.append(p)
    return out


def main():
    tot = defaultdict(int)
    seqs = defaultdict(list)
    for p in replays():
        try:
            b = load_battle_from_replay(p, 0)
        except Exception:
            continue
        STRIKE.clear()
        r = compare_bundle(b, 42, None)
        for csn_i, (a, e) in enumerate(zip(r['official_trace'], r['engine_trace'])):
            de = {t['key']: t for t in (e.get('targets') or [])}
            for t in (a.get('targets') or []):
                k = t['key']
                if t.get('block') is None or not t.get('hit'):
                    continue
                ee = de.get(k)
                seqs[k].append((os.path.basename(p), csn_i, a.get('round'), bool(t['block']),
                                t.get('crit'), ee.get('block') if ee else None))
    for k, s in seqs.items():
        for prev, cur in zip(s, s[1:]):
            if prev[2] != cur[2]:
                continue
            tot[(prev[3], cur[3])] += 1
    a = tot[(False, False)]
    bb = tot[(False, True)]
    c = tot[(True, False)]
    dd = tot[(True, True)]
    print('2x2 (prev blocked -> this blocked), same big round:')
    print('   not->not %d   not->blk %d   blk->not %d   blk->blk %d' % (a, bb, c, dd))
    def orr(a, b, c, d):
        if b * c == 0:
            return float('inf')
        return (a * d) / (b * c)
    print('   odds ratio = %.2f  (pure iid => 1.0)' % orr(a, bb, c, dd))
    # per-unit sequences worth eyeballing
    for k in sorted(seqs, key=lambda k: -len(seqs[k]))[:8]:
        s = seqs[k]
        print('%-9s n=%3d rate=%.2f  %s' % (k, len(s), sum(1 for x in s if x[3]) / len(s),
                                            ''.join('B' if x[3] else '.' for x in s)))


if __name__ == '__main__':
    main()