"""临时对比：python -B work/cmp/cmp.py <基线名> <新名>（work/cmp/*.json），逐场比较首差位置与胜负。"""
import json
import sys
from pathlib import Path

D = Path(__file__).parent


def load(n):
    d = json.loads((D / f"{n}.json").read_text(encoding="utf-8"))
    return {f"{Path(r['path']).name}#{r.get('report_index', 0)}": r for r in d["results"]}


def pos(r):
    d = r["first_divergence"]
    return d["action"] if d else 10 ** 6


a, b = load(sys.argv[1]), load(sys.argv[2])
later = [k for k in a if pos(b[k]) > pos(a[k])]
earlier = [k for k in a if pos(b[k]) < pos(a[k])]
changed = [k for k in a if pos(b[k]) == pos(a[k]) and a[k]["first_divergence"] != b[k]["first_divergence"]]
win_flip = [k for k in a if a[k]["winner_matches"] != b[k]["winner_matches"]]
print(f"胜负一致 {sum(r['winner_matches'] for r in a.values())} -> {sum(r['winner_matches'] for r in b.values())}")
print(f"首差后移 {len(later)}，前移 {len(earlier)}，同位置但内容变化 {len(changed)}")
for title, ks in (("后移", later), ("前移", earlier), ("同位变化", changed), ("胜负变化", win_flip)):
    for k in ks:
        x, y = a[k]["first_divergence"], b[k]["first_divergence"]
        print(f"[{title}] {k}: {x and (x['action'], x['field'])} -> {y and (y['action'], y['field'], y['official'], y['engine'])}"
              f" 胜负 {a[k]['winner_matches']}->{b[k]['winner_matches']}")
