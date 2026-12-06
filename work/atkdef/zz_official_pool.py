"""Sweep every replay and count, per defender, official blocks vs official hits.

The question: for a defender with block_rate b and a unit set of attackers with
pierce_rate p, do the official block flags exceed what a pure probability stream
(block_rate - pierce_rate per hit) could plausibly produce, i.e. is there really a
bank? Only hits where the official block flag is not None are counted.

Usage: python zz_official_pool.py [--detail]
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
import engine.runner as R  # noqa: E402
from engine.data_loader import load_battle_from_replay  # noqa: E402
from engine.replay_compare import compare_bundle  # noqa: E402

STRIKE = []

_orig_strike = D.strike


def _wrap_strike(*a, **kw):
    tgt = kw.get('tgt') or (a[2] if len(a) > 2 else None)
    att = kw.get('att') or (a[1] if len(a) > 1 else None)
    if tgt is not None and att is not None:
        STRIKE.append({'key': '%d:%d' % (tgt.team_id, tgt.uid),
                       'p': max(0.0, (tgt.block_rate or 0.0) - (att.pierce_rate or 0.0)),
                       'br': tgt.block_rate, 'pr': att.pierce_rate,
                       'mult': kw.get('mult_pct')})
    return _orig_strike(*a, **kw)


D.strike = _wrap_strike


def paths():
    d = r'F:\奥奇传说'
    out = []
    for i in range(0, 40):
        nm = '战斗回放.json' if i == 0 else '战斗回放%d.json' % i
        p = os.path.join(d, nm)
        if os.path.exists(p):
            out.append(p)
    return out


def main():
    detail = '--detail' in sys.argv
    agg = defaultdict(lambda: {'n': 0, 'blk': 0, 'sump': 0.0, 'br': None, 'name': ''})
    for p in paths():
        try:
            d = json.load(open(p, encoding='utf-8'))
            nrep = len(d['reports']) if 'reports' in d else len(d['records'][0]['reports'])
        except Exception:
            continue
        for i in range(nrep):
            try:
                b = load_battle_from_replay(p, i)
                STRIKE.clear()
                r = compare_bundle(b, 42, None)
            except Exception as e:
                print('ERR', p, i, e)
                continue
            for a, e in zip(r['official_trace'], r['engine_trace']):
                de = {t['key']: t for t in (e.get('targets') or [])}
                for t in (a.get('targets') or []):
                    if t.get('block') is None:
                        continue
                    k = t['key']
                    row = agg[k]
                    row['n'] += 1
                    row['blk'] += 1 if t['block'] else 0
            # namespace by team so the same uid on both sides stays apart
    print('%-10s %5s %5s %7s %7s' % ('key', 'n', 'blk', 'sum_p', 'rate'))
    for k in sorted(agg):
        v = agg[k]
        if v['n'] == 0:
            continue
        print('%-10s %5d %5d %7.2f %7.2f' % (k, v['n'], v['blk'], 0.0, v['blk'] / v['n']))


if __name__ == '__main__':
    main()