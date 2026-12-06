"""Raw official per-round hit streams straight from the replay JSON (no engine).

Replay layout: 战斗回放N.json -> records[k] -> reports[0] -> fr[f] -> rl[r]
  record fields: cti/cci (caster), csn (server round), orrt (1 = cast),
                 epbi (client skill id), si (client skill id), trl (target list)
  target fields: tti/tci (target), ishit, isbl, iscr, isIm, isse, tn (new stats)

The frozen-RNG corpus uses record index 0 of every replay (load_battle_from_replay(path, 0)),
so by default only records[0] is printed; pass --rec N to look at another record.

Usage: python zz_rec_raw.py [--rec N] [--verbose] [team:uid ...]
"""
import json
import os
import sys

D = r'F:\奥奇传说'


def files():
    out = []
    for i in range(0, 40):
        nm = '战斗回放.json' if i == 0 else '战斗回放%d.json' % i
        p = os.path.join(D, nm)
        if os.path.exists(p):
            out.append(p)
    return out


def main(argv):
    rec_idx = 0
    verbose = False
    want = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == '--rec':
            rec_idx = int(argv[i + 1])
            i += 2
            continue
        if a in ('-v', '--verbose'):
            verbose = True
        elif ':' in a:
            want.append(a)
        i += 1
    for p in files():
        d = json.load(open(p, encoding='utf-8'))
        recs = d.get('records') or []
        if rec_idx >= len(recs):
            continue
        rep = (recs[rec_idx].get('reports') or [{}])[0]
        rows = []
        for frame in rep.get('fr') or []:
            for r in frame.get('rl') or []:
                if r.get('orrt', 1) != 1 or 'cci' not in r:
                    continue
                for t in r.get('trl') or []:
                    key = '%d:%d' % (t.get('tti'), t.get('tci'))
                    if want and key not in want:
                        continue
                    rows.append((key, r.get('csn'), '%d:%d' % (r['cti'], r['cci']),
                                 r.get('epbi'), r.get('si'), t.get('ishit'),
                                 t.get('isbl'), t.get('isIm')))
        if not rows:
            continue
        for key in (want or sorted({r[0] for r in rows})):
            sub = [r for r in rows if r[0] == key]
            if not sub:
                continue
            print('==== %s rec%d  %s n=%d' % (os.path.basename(p), rec_idx, key, len(sub)))
            br = None
            acc = []
            for k, csn, att, epbi, si, hit, blk, im in sub:
                if csn != br:
                    if br is not None:
                        print('  r%-3s %s' % (br, ''.join(acc)))
                    br = csn
                    acc = []
                if verbose:
                    print('     att=%-7s epbi=%-7s si=%-7s ishit=%-5s isbl=%-5s isIm=%s'
                          % (att, epbi, si, hit, blk, im))
                acc.append('B' if blk else ('x' if im else ('.' if hit else '-')))
            if br is not None:
                print('  r%-3s %s' % (br, ''.join(acc)))


if __name__ == '__main__':
    main(sys.argv[1:])