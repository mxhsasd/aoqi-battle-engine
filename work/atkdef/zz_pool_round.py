"""Per-big-round block accounting for a single defender in official vs engine (frozen RNG).

Usage:  python zz_pool_round.py <team>:<uid> [report files...]

Official side: prints per big round the ordered block flags and the sum of the
probability each hit would roll (attacker.pierce_rate / defender.block_rate sampled
at the moment the engine strike() runs), so we can test "pure probability stream".
Engine side: prints per big round the block flags and the block_point bank at the
moment that round started (captured around _phase_big_round_start).
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'work', 'atkdef'))

import deterministic as det  # noqa: E402

det.install(0.5)

import engine.damage as D  # noqa: E402
import engine.runner as R  # noqa: E402
from engine.data_loader import load_battle_from_replay  # noqa: E402
from engine.replay_compare import compare_bundle  # noqa: E402

BANK = {'start': {}}
HITP = []

_orig_big = R.BattleEngine._phase_big_round_start


def _wrap_big(self, br):
    _orig_big(self, br)
    for tid in (0, 1):
        for u in self.sides[tid].all_roster():
            BANK['start'][(tid, u.uid, br)] = u.block_point


R.BattleEngine._phase_big_round_start = _wrap_big

_orig_strike = D.strike


def _wrap_strike(*a, **kw):
    tgt = kw.get('tgt') or (a[2] if len(a) > 2 else None)
    att = kw.get('att') or (a[1] if len(a) > 1 else None)
    mult = kw.get('mult_pct')
    if tgt is not None and att is not None:
        HITP.append({'key': '%d:%d' % (tgt.team_id, tgt.uid),
                     'p': max(0.0, (tgt.block_rate or 0.0) - (att.pierce_rate or 0.0)),
                     'br': getattr(tgt, 'block_rate', None),
                     'pr': getattr(att, 'pierce_rate', None),
                     'bp': getattr(tgt, 'block_point', None),
                     'mult': mult})
    return _orig_strike(*a, **kw)


D.strike = _wrap_strike


def main(spec, names):
    team, uid = (int(x) for x in spec.split(':'))
    key = '%d:%d' % (team, uid)
    for nm in names:
        path = os.path.join(r'F:\奥奇传说', nm)
        b = load_battle_from_replay(path, 0)
        BANK['start'].clear()
        HITP.clear()
        r = compare_bundle(b, 42, None)
        print('==== %s  unit %s' % (nm, key))
        rows = []
        for a, e in zip(r['official_trace'], r['engine_trace']):
            d = {t['key']: t for t in (a.get('targets') or [])}
            de = {t['key']: t for t in (e.get('targets') or [])}
            ot = d.get(key)
            et = de.get(key)
            if ot is None and et is None:
                continue
            rows.append((a.get('round'),
                         'B' if (ot or {}).get('block') else ('.' if ot else ' '),
                         'B' if (et or {}).get('block') else ('.' if et else ' '),
                         (et or {}).get('effect_log')))
        br = None
        acc = []
        for csn, ob, eb, log in rows:
            if csn != br:
                if br is not None:
                    flush(br, key, acc)
                br = csn
                acc = []
            acc.append((ob, eb, log))
        if br is not None:
            flush(br, key, acc)
        for (t_, u_, b_), v in sorted(BANK['start'].items()):
            if t_ == team and u_ == uid:
                print('   bank@r%-2d = %.0f' % (b_, v))


def flush(br, key, acc):
    o = ''.join(x[0] for x in acc)
    e = ''.join(x[1] for x in acc)
    print('  r%-2d n=%2d  O:%-12s E:%-12s Ob=%d Eb=%d' % (br, len(acc), o, e, o.count('B'), e.count('B')))
    for ob, eb, log in acc:
        if ob == 'B':
            print('      O hit, engine:', eb, log)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2:] or ['战斗回放17.json'])