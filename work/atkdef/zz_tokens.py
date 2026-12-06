"""Token / mode dump: which cast records exist and what sits in the mode bytes.

We look for a per-castor state token that would carry the block budget:
  eps  = cast execution param list
  ses  = cast echo/seed flag
  epbi = client skill id
  cn   = cast result node (ahp/avg/bd_bfs ...)

Usage: python zz_tokens.py [file] [record] [defender_uid ...]
"""
import json
import os
import sys

D = r'F:\奥奇传说'


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(D, '战斗回放17.json')
    rec = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    focus = set(int(x) for x in sys.argv[3:])
    j = json.load(open(path, encoding='utf-8'))
    rep = j['records'][rec]['reports'][0]
    for frame in rep.get('fr') or []:
        for r in frame.get('rl') or []:
            if 'cci' not in r:
                continue
            hits = []
            for t in r.get('trl') or []:
                if not t.get('ishit'):
                    continue
                hits.append('%d:%s' % (t['tci'], 'B' if t.get('isbl') else '.'))
            if not hits:
                continue
            if focus and not any(int(h.split(':')[0]) in focus for h in hits):
                continue
            cn = r.get('cn') or {}
            print('r%-2s %d:%-5d pr=%-2s epbi=%-7s ses=%s eps=%-10s seq=%s/%s cn=%s | %s' % (
                r.get('csn'), r.get('cti'), r.get('cci'), r.get('pr'), r.get('epbi'),
                r.get('ses'), json.dumps(r.get('eps'), ensure_ascii=False)[:10],
                r.get('seqa'), r.get('seqb'),
                json.dumps({k: v for k, v in cn.items()
                            if k in ('avg', 'ahp', 'att_hps', 'att_shps', 'bd_bfs',
                                     'ad_bfs', 'ab_hps', 'att_vgs')}, ensure_ascii=False)[:80],
                ' '.join(hits)))


if __name__ == '__main__':
    main()