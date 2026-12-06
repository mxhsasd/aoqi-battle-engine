"""Pool-budget fit: does "blocks per round" look like a spent budget for the high-block units?

Per defender & replay we print the round-by-round sequence plus the count of
blocks in the first round vs later rounds. A per-round budget that is NOT
refreshed reads as "k blocks in round 1, then silence".
"""
import json
import os
import sys

D = r'F:\奥奇传说'


def main():
    data = {}
    for i in range(0, 40):
        nm = '战斗回放.json' if i == 0 else '战斗回放%d.json' % i
        p = os.path.join(D, nm)
        if not os.path.exists(p):
            continue
        j = json.load(open(p, encoding='utf-8'))
        if not j.get('records'):
            continue
        rep = j['records'][0]['reports'][0]
        for fr in rep.get('fr') or []:
            for r in fr.get('rl') or []:
                if 'cci' not in r or r.get('orrt') != 1:
                    continue
                for t in r.get('trl') or []:
                    if not t.get('ishit'):
                        continue
                    data.setdefault(t.get('tci'), {}).setdefault(nm, []).append(
                        (r.get('csn'), r.get('cci'), r.get('pr'), bool(t.get('isbl'))))
    tot = {}
    for uid in sorted(data):
        rows = [(nm, x) for nm, s in data[uid].items() for x in s]
        n = len(rows)
        b = sum(1 for _, x in rows if x[3])
        tot[uid] = (n, b)
    print('defenders with >=8 hits, sorted by block rate:')
    for uid, (n, b) in sorted(tot.items(), key=lambda kv: -kv[1][1] / max(1, kv[1][0])):
        if n < 8:
            continue
        print('  %-8s n=%3d blocked=%3d rate=%.2f' % (uid, n, b, b / n))
    print()
    for uid in (3258, 1653, 1666):
        print('=== %s (round-by-round, B=block *=no-hit)' % uid)
        for nm, s in data[uid].items():
            by = {}
            for csn, att, pr, bl in s:
                by.setdefault(csn, []).append('B' if bl else '.')
            print('  %-16s %s' % (nm, ' | '.join(''.join(v) for _, v in sorted(by.items()))))


if __name__ == '__main__':
    main()