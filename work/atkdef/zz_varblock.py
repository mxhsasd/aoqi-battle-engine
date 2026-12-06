"""Variable-length record walker over an official replay (record 0 of any replay).

For every defender, prints the official hit sequence in CAST order with the
attacker's normal/ult flag and the aggressor, and annotates blocks that looked
unexplained under a "probability = block_rate - pierce_rate" model.

Usage: python zz_varblock.py <file> [defender_uid]
"""
import json
import os
import sys

D = r'F:\奥奇传说'


def main():
    fn = sys.argv[1]
    focus = sys.argv[2] if len(sys.argv) > 2 else None
    path = fn if os.path.isabs(fn) else os.path.join(D, fn)
    j = json.load(open(path, encoding='utf-8'))
    rep = j['records'][0]['reports'][0]
    for fr in rep.get('fr') or []:
        for r in fr.get('rl') or []:
            if 'cci' not in r:
                continue
            o = r.get('orrt')
            if o == 2:
                continue
            for t in r.get('trl') or []:
                if not t.get('ishit'):
                    continue
                d = '%d:%d' % (t.get('tti'), t.get('tci'))
                if focus and d.split(':')[1] != str(focus):
                    continue
                print('r%-2s %s <- %d:%-6s pr=%-3s b=%d hp=%s' % (
                    r.get('csn'), d, r.get('cti'), r.get('cci'), r.get('pr'),
                    int(bool(t.get('isbl'))), (t.get('tn') or {}).get('ahp')))


if __name__ == '__main__':
    main()