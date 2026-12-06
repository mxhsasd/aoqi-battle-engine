"""Structure dump of one official replay record: actors, casts and per-round action order.

Usage: python zz_structure.py [file] [record]
"""
import json
import os
import sys

D = r'F:\奥奇传说'


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(D, '战斗回放17.json')
    rec = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    j = json.load(open(path, encoding='utf-8'))
    record = j['records'][rec]
    print('record keys:', list(record.keys()))
    rep = (record.get('reports') or [{}])[0]
    print('report keys:', list(rep.keys()))
    cur = None
    for fi, frame in enumerate(rep.get('fr') or []):
        for r in frame.get('rl') or []:
            csn = r.get('csn')
            if csn != cur:
                cur = csn
                print('--- round %s' % csn)
            cast = {k: v for k, v in r.items()
                    if k not in ('trl', 'tn', 'rl', 'fr')}
            print('  %s' % json.dumps(cast, ensure_ascii=False))
            for t in r.get('trl') or []:
                keys = {k: v for k, v in t.items() if k != 'tn'}
                print('      T %s' % json.dumps(keys, ensure_ascii=False))


if __name__ == '__main__':
    main()