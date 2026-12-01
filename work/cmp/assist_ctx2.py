"""临时排查：同队有 7356 时，各精灵超杀后是否紧跟协战（按 race_id 统计）。"""
import glob, json, sys
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engine.data_loader import extract_reports, load_battle_from_replay
from engine.replay_compare import official_actions
yes, no = Counter(), Counter()
ex = {}
for p in sorted(glob.glob('F:/奥奇传说/战斗回*.json')):
    b = load_battle_from_replay(p, 0)
    units = {(u.team_id, u.uid): u for u in b.team0_units + b.team1_units}
    sp = {k for k, u in units.items() if u.race_id == 7356}
    off = official_actions(b.raw_br)
    for k, a in enumerate(off[:-1]):
        key = tuple(a['actor'])
        if not a['is_super'] or key in sp or not any(s[0] == key[0] for s in sp):
            continue
        rid = units[key].race_id if key in units else key
        nxt = tuple(off[k + 1]['actor'])
        if nxt in sp:
            yes[rid] += 1
        else:
            no[rid] += 1
            ex.setdefault(rid, (Path(p).name, k + 1))
for rid in sorted(set(yes) | set(no), key=str):
    print(rid, 'follow', yes[rid], 'not', no[rid], ex.get(rid))
