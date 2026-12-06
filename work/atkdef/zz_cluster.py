"""Per-defender official block streak / cluster analysis (raw replay JSON, record 0).

For every defender we list the round-by-round ordered block flags and then a few
summary statistics that discriminate the two candidate mechanisms:
  * independent Bernoulli(block_rate - pierce_rate) per hit  -> runs ~ geometric
  * a per-big-round block budget that is refreshed every round -> blocks cluster
    inside a round and are followed by a hard stop

Usage: python zz_cluster.py [top N]
"""
import json
import os
import sys
from collections import defaultdict

D = r'F:\奥奇传说'


def files():
    out = []
    for i in range(0, 40):
        nm = '战斗回放.json' if i == 0 else '战斗回放%d.json' % i
        p = os.path.join(D, nm)
        if os.path.exists(p):
            out.append(p)
    return out


def main(top):
    per_round = defaultdict(dict)   # (file, key) -> {round: [flags]}
    for p in files():
        d = json.load(open(p, encoding='utf-8'))
        recs = d.get('records') or []
        if not recs:
            continue
        rep = (recs[0].get('reports') or [{}])[0]
        for frame in rep.get('fr') or []:
            for r in frame.get('rl') or []:
                if r.get('orrt', 1) != 1 or 'cci' not in r:
                    continue
                for t in r.get('trl') or []:
                    if not t.get('ishit') or t.get('isbl') is None:
                        continue
                    k = '%d:%d' % (t.get('tti'), t.get('tci'))
                    per_round[(os.path.basename(p), k)].setdefault(r.get('csn'), []).append(t['isbl'])
    rows = sorted(per_round.items(), key=lambda kv: -sum(len(v) for v in kv[1].values()))[:top]
    for (f, k), rounds in rows:
        pat = ' | '.join(''.join('B' if b else '.' for b in v) for _, v in sorted(rounds.items()))
        print('%-16s %-8s %s' % (f, k, pat))


if __name__ == '__main__':
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 14)