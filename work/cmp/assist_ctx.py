"""临时排查：列出官方战报中 7356 协战前的行动（是否紧跟超杀、之前是否有连携）。"""
import glob, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from engine.data_loader import extract_reports, load_battle_from_replay
from engine.replay_compare import official_actions
for p in sorted(glob.glob('F:/奥奇传说/战斗回*.json')):
    n = len(extract_reports(json.loads(Path(p).read_text(encoding='utf-8-sig'))))
    for i in range(n):
        b = load_battle_from_replay(p, i)
        sp = {(u.team_id, u.uid) for u in b.team0_units + b.team1_units if u.race_id == 7356}
        if not sp:
            continue
        off = official_actions(b.raw_br)
        for k, a in enumerate(off[:40]):
            if tuple(a['actor']) in sp and k:
                prev = off[k - 1]
                print(Path(p).name, i, k + 1, 'prev', prev['actor'], prev['is_super'], prev.get('fbs'), '| prev2', off[k-2]['actor'] if k > 1 else None, off[k-2].get('fbs') if k>1 else None)
        break
