"""Minimal block-probability check for a single replay/record.

Reports, per defender, every official hit with:
  br  = base_block_rate, hu = 幻 (huan) stacks, pr = attacker pierce_rate,
  pe  = effective block chance if the 幻 / pierce ban is applied the way the
        official replay behaves (br stacks -> probability nil while 幻 > 0),
  b   = official block flag.
Then prints the 2x2 of (pe>0, blocked) to falsify / support the model.

Usage: python zz_minimal.py [file] [record]
"""
import json
import os
import sys

D = r'F:\奥奇传说'


def stream(path, rec):
    j = json.load(open(path, encoding='utf-8'))
    rep = (j['records'][rec].get('reports') or [{}])[0]
    rows = []
    for frame in rep.get('fr') or []:
        for r in frame.get('rl') or []:
            if r.get('orrt', 1) != 1 or 'cci' not in r:
                continue
            for t in r.get('trl') or []:
                if not t.get('ishit') or t.get('isbl') is None:
                    continue
                rows.append({
                    'rnd': r.get('csn'), 'csn': r.get('csn'),
                    'def': '%d:%d' % (t.get('tti'), t.get('tci')),
                    'att': '%d:%d' % (r.get('cti'), r.get('cci')),
                    'epbi': r.get('epbi'),
                    'b': bool(t['isbl']),
                    'tn': t.get('tn') or {},
                })
    return rows


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(D, '战斗回放17.json')
    rec = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    rows = stream(path, rec)
    per = {}
    for r in rows:
        per.setdefault(r['def'], []).append(r)
    for d, s in per.items():
        print('==== %s n=%d blocks=%d' % (d, len(s), sum(1 for x in s if x['b'])))
        for x in s:
            tn = x['tn']
            print('   r%-2s att=%-8s epbi=%-4s b=%d  ahp=%-9s avg=%-4s '
                  'att_hps=%s att_shps=%s bd=%s ad=%s' % (
                      x['rnd'], x['att'], x['epbi'], x['b'], tn.get('ahp'),
                      tn.get('avg'), tn.get('att_hps'), tn.get('att_shps'),
                      tn.get('bd_bfs'), tn.get('ad_bfs')))


if __name__ == '__main__':
    main()